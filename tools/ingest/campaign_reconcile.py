"""
Campaign reconcile — make Instantly (or Smartlead) match the Campaigns tab of
the Outreach Planner, and fail loudly while it doesn't.

**The tab is the routing table and the authority** (decisions.md, 2026-09-15):
every non-blank row of `Campaigns` is exactly one campaign carrying the exact
tab name. The planner routes a person by naming a row; dispatch pushes into
the id in the provider's id column. If a row has no id, or two rows share
one, or the campaign behind an id is called something else, routing is a
guess — and a guess in this system sends the wrong copy to a real person.

So this module is two things at once, deliberately:

    a reconciler   `--apply` renames and creates until the provider matches
    the routing e2e test   the `check` stage runs on every run, dry or apply,
                           and a non-empty check means exit 1

Stages, each a ledger (`context/process/e2e-tests.md` §4):

    table    every non-blank tab row -> a parsed row, or a name grammar stop
    copy     SMARTLEAD ONLY: joins each row to its copy-doc section by name
             and refuses anything that cannot become a real sequence —
             missing section, no steps, a multi-variant step (unresolved
             against the live Smartlead API), or a `COPY PENDING` body.
             Never created on the Instantly path.
    match    one action per row, in tab order: unchanged / rename / adopt /
             create. Tab order matters: the FIRST row carrying a shared id
             keeps it, later rows are created as clones of it (Instantly) or
             built fresh from the copy doc (Smartlead)
    apply    `--apply` only: the writes, each verified by reading the
             campaign back — a field the vendor 2xx'd but silently never
             applied is a stop, not a pass
    check    the outcome test: every row is exactly one correctly named,
             configured campaign. Dry runs it against CURRENT provider state,
             so a dry run reports exactly what an apply would fix
    orphans  every provider campaign whose name looks like a tab name but
             isn't in the tab. Reported, never deleted — this tool has no
             delete path at all

Nothing here changes a campaign's `status`. On Instantly, renames go through
`InstantlyProvider.rename_campaign` (never `update_campaign`, which by
convention never carries a `name` key — renaming is not configuring); this
is the one sanctioned name write in the repo, and its body is exactly
`{"name": ...}`. `rename_campaign` also absorbs Instantly's pause-on-any-
PATCH behaviour on its own — see `InstantlyProvider._patch_and_recover` in
`instantly.py` — so a rename that pauses an Active campaign is repaired at
the client, not here. On Smartlead, a rename Smartlead cannot actually apply
(§7 Q1 of the migration design) degrades to a `create` and the old campaign
is left to the `orphans` report.

**Provider-aware id column** (WP12): `ID_COLUMN` ("B") stays the module
default so nothing that already reads it drifts; `id_column`/`id_index`
pick the right column and the right grid index for whichever provider is
running. Column B is the Instantly id, frozen, and is NEVER written by the
Smartlead path — its header is renamed to `instantly_id` only behind the
explicit, off-by-default `--rename-b-header` flag; every run prints the
current header instead so a human can do it by hand. Smartlead's id lives in
a brand-new column placed immediately after `live` (column J) — closer than
the design doc originally proposed, same purpose, never overlapping B.

Column J (`live`) is still never written by any tool. Flipping a row live
stays a human act after `preflight.py` passes (`06-instantly-dispatch.md`,
node 1).

    python3 -m tools.ingest.campaign_reconcile                       # dry run, Instantly
    python3 -m tools.ingest.campaign_reconcile --provider smartlead  # dry run, Smartlead
    python3 -m tools.ingest.campaign_reconcile --apply               # the only thing that writes
    python3 -m tools.ingest.campaign_reconcile --selftest            # fixtures only, no network, no sheet
    python3 -m tools.ingest.campaign_reconcile --label dry-1         # its own run report

Secrets come from `.env`:

    set -a && . ./.env && set +a && python3 -m tools.ingest.campaign_reconcile

Run report: `tools/ingest/runs/<date>-campaign-reconcile[-<label>][-apply].json`.
Exit 0 only when the check stage is empty — the command IS the test.
"""
from __future__ import annotations

import argparse
import copy
import csv
import dataclasses
import json
import os
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .dispatch import REQUIRED_BCC
from .instantly import InstantlyProvider
# Private on purpose in `instantly_setup`, imported here on purpose: the delay
# pattern and the read-back verification are invariants of the workspace, not
# of that script. Two copies would be two things to keep in step.
from .instantly_setup import _replace_delays, _verify_patch, target_delays
from .ledger import Ledger
from .provider import Account, Campaign, Step, Variant, resolved_name as resolved_provider_name
from .report import now_iso, runs_dir, write_report
from . import copy_doc
from . import smartlead
from .smartlead import SmartleadCreateIncomplete, SmartleadRenameUnsupported

TOOL = "campaign_reconcile"

# ─────────────────────────────────────────────────────────────── the tab

SHEET_ID = "1kQGmoW1n1RA4n_nzf9867MzVTI272-hhx_TMU48no90"
TAB = "Campaigns"
TAB_RANGE = f"'{TAB}'!A1:N200"          # widened from M — column N is the seat owner
GSHEETS = os.path.expanduser("~/bin/gsheets")

# Column letters, because the write-back targets one cell by name.
# `ID_COLUMN` stays the module default (Instantly, column B) so nothing that
# already imports it drifts — `id_column()`/`id_index()` below are the
# provider-aware readers everything new goes through. J (`live`) is a human
# decision and no write in this module can ever reach it: every write is a
# single-cell range.
ID_COLUMN = "B"
SMARTLEAD_ID_COLUMN = "K"
SMARTLEAD_ID_HEADER = "Smartlead id"
INSTANTLY_ID_HEADER = "instantly_id"
HEYREACH_ID_COLUMN = "M"
HEYREACH_ID_HEADER = "HeyReach id"
CHANNEL_COLUMN = "L"
CHANNEL_HEADER = "channel"
# Decision (context/process/decisions.md, 2026-09-17 "Refinement"): LinkedIn
# campaigns are dedicated to one seat each. Column N holds the seat owner's
# first name (`Luka` or `Mahan`), blank for rows not live — see
# `resolve_seat_name`/`is_row_live` below for how it's enforced.
SEAT_COLUMN = "N"
SEAT_HEADER = "seat"

# Header order, verified live 2026-09-15. Read by position, not by header
# text: the Sheets API truncates trailing empty cells, so a row can be 8
# cells long and still be complete. Column K is the Smartlead id, added
# immediately after J (`live`) — the design doc's own draft proposed a column
# two further over; this package's standing instruction is the closer one,
# same purpose. Columns L/M (channel, HeyReach id) added 2026-09-16 for the
# LinkedIn go-live — see the "channel rule" section below.
COL_NAME, COL_ID, COL_NICHE, COL_SUBNICHE = 0, 1, 2, 3
COL_LEVEL, COL_PERSONA, COL_SIZE, COL_USECASE = 4, 5, 6, 7
COL_VARS, COL_LIVE = 8, 9
COL_SMARTLEAD_ID = 10
COL_CHANNEL, COL_HEYREACH_ID = 11, 12
COL_SEAT = 13

# The tab's channel column (L) selects the provider per row: Email routes
# through Instantly/Smartlead, LinkedIn through HeyReach. A blank cell reads
# as Email so every campaign written before this column existed keeps
# routing exactly as it always did — see `row_channel`/`select_channel`
# below, which are what actually enforce this, symmetrically, for every
# provider.
CHANNEL_EMAIL, CHANNEL_LINKEDIN = "Email", "LinkedIn"
PROVIDER_CHANNEL = {"instantly": CHANNEL_EMAIL, "smartlead": CHANNEL_EMAIL,
                    "heyreach": CHANNEL_LINKEDIN}

_PROVIDER_LABEL = {"instantly": "Instantly", "smartlead": "Smartlead", "heyreach": "HeyReach"}


def id_column(provider_name: str) -> str:
    """The tab column letter holding this provider's authoritative id."""
    if provider_name == "instantly":
        return ID_COLUMN
    if provider_name == "smartlead":
        return SMARTLEAD_ID_COLUMN
    if provider_name == "heyreach":
        return HEYREACH_ID_COLUMN
    raise ValueError(f"unknown provider {provider_name!r}")


def id_index(provider_name: str) -> int:
    """The same column, as a 0-indexed grid position."""
    if provider_name == "instantly":
        return COL_ID
    if provider_name == "smartlead":
        return COL_SMARTLEAD_ID
    if provider_name == "heyreach":
        return COL_HEYREACH_ID
    raise ValueError(f"unknown provider {provider_name!r}")


def channel_for(provider_name: str) -> str:
    """The tab channel this provider's rows must carry — Email for
    instantly/smartlead, LinkedIn for heyreach (decisions.md 2026-09-16
    18:16: column L `channel` selects the provider per campaign row)."""
    return PROVIDER_CHANNEL.get(provider_name, CHANNEL_EMAIL)


def row_channel(row: "TabRow") -> str:
    """Column L, verbatim. Blank or whitespace-only reads as Email so
    every campaign row written before this column existed keeps routing
    exactly as it always did — the LinkedIn rows are the only ones that
    ever need to say otherwise."""
    value = (row.channel or "").strip()
    return value if value else CHANNEL_EMAIL


def select_channel(rows: list["TabRow"], channel: str) -> tuple[list["TabRow"], list[dict]]:
    """`(kept, excluded)` — SYMMETRIC for every provider: an instantly or
    smartlead run excludes every `LinkedIn` row, a heyreach run excludes
    everything else. Excluded rows never arrive at any stage (the same
    treatment blank separator rows already get in `tab_rows`); the count
    belongs on `Run`, the rows themselves in the report's
    `extra["excluded_rows"]` — the row, never only a tally, same law as
    every stop in this file. Without this, the 8 new `li/` tab rows would
    break the email path's passing routing count."""
    kept: list["TabRow"] = []
    excluded: list[dict] = []
    for row in rows:
        rc = row_channel(row)
        if rc == channel:
            kept.append(row)
        else:
            excluded.append({"row": row.row, "name": row.name, "channel": rc})
    return kept, excluded


# ─────────────────────────────────────────────────────────── the vocabulary

# Closed, per-stage, and local to this module: `reasons.py` is the
# ingest/dispatch station vocabulary — different stages, different tool.
VOCABULARY: dict[str, frozenset] = {
    # `table:name_too_long` is heyreach-only — HeyReach caps a campaign
    # name at 50 chars (research §9); the email path's names never exceed
    # it in practice, but the check is real vocabulary, not dead code.
    # `table:seat_required` is heyreach-only too (decisions.md, 2026-09-17
    # "Refinement"): a LIVE LinkedIn row with a blank column N never gets
    # this far without a name for `assign_accounts` to resolve.
    "table": frozenset({"table:bad_name", "table:duplicate_name", "table:name_too_long",
                       "table:seat_required"}),
    # Smartlead AND heyreach — the Instantly path never creates this stage.
    # `copy:no_steps` (a `spec.steps` empty check) was removed here (WP12
    # review, 2026-09-15): `copy_doc._parse_steps` guarantees at least one
    # step with at least one variant or raises `CopyDocError` — a
    # `CampaignSpec` with zero steps can never actually reach this stage, so
    # the branch was permanently dead code, closed-vocabulary or not.
    # `copy:not_approved`/`copy:note_too_long`/`copy:missing_message`/
    # `copy:note_arm_mismatch` are heyreach-only (`linkedin_copy_stage`);
    # everything else here is smartlead-only (`copy_stage`) — one shared
    # ledger stage name, two disjoint stop vocabularies living in the same
    # set.
    "copy": frozenset({"copy:no_section", "copy:malformed_section", "copy:copy_pending",
                       "copy:unmapped_variable", "copy:multi_variant_unsupported",
                       "copy:required_var_dropped", "copy:not_approved",
                       "copy:note_too_long", "copy:missing_message",
                       "copy:note_arm_mismatch"}),
    # `match:seat_ambiguous` is heyreach-only: column N names a first name
    # two connected seats share, and the cell's own second word (if any)
    # still doesn't pick one — a tab-authorship defect, judged the moment
    # `accounts()` is fetched, whether or not `--apply` ever runs.
    "match": frozenset({"match:id_not_found", "match:no_source", "match:ambiguous_name",
                       "match:seat_ambiguous"}),
    # `apply:seat_missing` is heyreach-only: column N names exactly one
    # seat, but no CURRENTLY connected account carries that first name —
    # an environment/readiness fact (the seat may reconnect), distinct
    # from `apply:no_seats` (nothing connected at all, no name to check
    # against either) and from `match:seat_ambiguous` (a tab defect).
    "apply": frozenset({"apply:api_error", "apply:verify_failed",
                        "apply:sheet_write_failed", "apply:incomplete_build",
                        "apply:no_seats", "apply:seat_missing"}),
    # `check:seat_mismatch` is heyreach-only: a row that names a seat in
    # column N is held to the dedicated-seat rule — the live campaign's
    # assigned accounts must equal EXACTLY that one seat, nothing more,
    # nothing less. This is a ROUTING defect (which seat sends the
    # message is an identity/safety fact, decisions.md), never folded
    # into `_CONFIG_ONLY_REASON` the way the older, blank-seat-cell
    # `check:not_configured`/`no_seat_assigned` reading still is.
    "check": frozenset({"check:missing_id", "check:shared_id",
                        "check:name_mismatch", "check:incomplete_build",
                        "check:copy_pending", "check:vars_missing",
                        "check:not_configured", "check:upstream_refused",
                        "check:variants_mismatch", "check:campaign_failed",
                        "check:sequence_mismatch", "check:seat_mismatch"}),
    "orphans": frozenset({"orphans:not_in_tab"}),
}

# Informational only — never changes a row's fate. `copy:signature_stripped`
# (design §3.2's transformation (b)) is set from `copy_doc.CampaignSpec.
# signature_stripped`, which `copy_doc._parse_section` computes BEFORE
# `strip_signature` deletes the token — this module never re-parses or
# re-derives it (WP12 review fix, 2026-09-15: this flag was previously
# unreachable and the flag list below was the only trace of it).
FLAGS: dict[str, frozenset] = {
    # `copy:delay_defaulted`/`copy:no_note_request`/`copy:approval_unmarked`
    # are heyreach-only (`linkedin_copy_stage`); the other three are
    # smartlead-only (`copy_stage`).
    "copy": frozenset({"copy:signature_stripped", "copy:unfillable_variable",
                       "copy:variants_dropped", "copy:delay_defaulted",
                       "copy:no_note_request", "copy:approval_unmarked"}),
    # Smartlead AND heyreach: an empty-id-column row adopted a live
    # campaign purely by exact name match (`plan`'s bottom branch,
    # `_copy_driven(provider_name)`) rather than by a tab-declared id —
    # worth a note on the run report even though it's the correct,
    # intended recovery path (first proven necessary by the 2026-09-15
    # Smartlead apply that created 35 campaigns and stopped on every
    # schedule write before an id was ever written back; the live HeyReach
    # workspace already holds look-alike campaigns for the same reason).
    "match": frozenset({"match:adopted_by_name"}),
    # New stage key (WPL3): informational only, heyreach-only —
    # `_sequence_mismatch` found the live campaign's copy matched the doc
    # only after both sides were canonicalised through single-brace ->
    # double-brace token syntax (WPL1 stores HeyReach's own `{token}`
    # spelling on both write and read).
    "check": frozenset({"check:token_syntax_normalised"}),
}


# ──────────────────────────────────────────────────────────── name grammar

APPROACHES = ("sales", "podcast", "mentorship", "content")
FUNCTIONS = ("Ops", "Leasing", "Maintenance")
LEVELS = ("L1", "L2", "L3", "L4")
SIZE_RE = re.compile(r"^\d+-\d+$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
VAR_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")

# HeyReach caps a campaign name at 50 characters (research §9). The `li/`
# names in the strategy doc are all under it; this is a defensive stop, not
# a naming convention change.
HEYREACH_NAME_MAX = 50
NOTE_FLAGS = ("note", "no-note")

# The env var `--heyreach-seats` falls back to when the flag is not given.
# Neither this constant nor `resolved_heyreach_seat_ids` picks a seat id of
# its own — an operator who has confirmed the real connected seats in the
# HeyReach UI supplies them here; that stays true even when `li_account/
# GetAll` itself is the thing returning 0 (open issue recorded in
# tools/ingest/CLAUDE.md's "Live finding" note under WPL1 — not resolved
# by guessing a default seat here either).
HEYREACH_SEAT_IDS_ENV = "HEYREACH_SEAT_IDS"


def resolved_heyreach_seat_ids(cli_value: str | None) -> tuple[str, ...]:
    """`--heyreach-seats` wins over `$HEYREACH_SEAT_IDS`; either is a
    comma-separated list of raw seat ids (`heyreach.Client.assign_accounts`
    already accepts numeric ids as well as emails). Blank entries and
    surrounding whitespace are dropped; `None`/empty input is `()`."""
    raw = cli_value if cli_value is not None else os.environ.get(HEYREACH_SEAT_IDS_ENV)
    if not raw:
        return ()
    return tuple(s.strip() for s in raw.split(",") if s.strip())


def is_row_live(row: "TabRow") -> bool:
    """Column J, canonicalised the same way `tools/planner/sheet.py` reads
    it (`(cell(9) or '').strip().upper() == 'TRUE'`) — one definition of
    "live" for the whole tab, never re-derived differently in either
    module."""
    return (row.live or "").strip().upper() == "TRUE"


def _account_first_last(acct: Account) -> tuple[str, str]:
    """`(first, last)`, best-effort: `raw['firstName']`/`raw['lastName']`
    when the provider carries them (HeyReach's real `li_account/GetAll`
    shape), else split on the first whitespace of `from_name`. `("", "")`
    when neither is available — never raises."""
    raw = acct.raw or {}
    first = (raw.get("firstName") or "").strip()
    last = (raw.get("lastName") or "").strip()
    if not first and acct.from_name:
        parts = acct.from_name.split(None, 1)
        first = parts[0] if parts else ""
        last = parts[1] if len(parts) > 1 else ""
    return first, last


def resolve_seat_name(cell: str, accounts: dict[str, Account]) -> tuple[str | None, str]:
    """The Campaigns tab's column N cell (a first name, e.g. `Luka`, or
    `First Last` when a first name alone is ambiguous) resolved against
    currently connected HeyReach seats (`HeyReachProvider.accounts()`,
    keyed by lowercased email/profile/`heyreach:<id>` — see that method's
    own docstring). Returns `(seat_key, problem)`:

        (key, "")           exactly one connected seat matches — `key` is
                            the same `accounts()` dict key both
                            `assign_accounts` and `CheckView.senders`
                            speak, so callers never have to translate it
        (None, "missing")   no connected seat has this first name (or the
                            cell was blank) — decisions.md's
                            `apply:seat_missing` / `check:seat_mismatch`
        (None, "ambiguous") two or more connected seats share the first
                            name and the cell is one word, OR the cell's
                            second word (a `firstName lastName` disambig-
                            uator) still matches more than one — decisions.
                            md's `match:seat_ambiguous`

    Pure — no network, no ledger — so both `plan()` and `judge_check()`
    call it directly against whatever `accounts()` snapshot the caller
    already fetched."""
    name = (cell or "").strip()
    if not name:
        return None, "missing"
    tokens = name.split()
    wanted_first = tokens[0].lower()
    by_first = [(key, acct) for key, acct in accounts.items()
               if _account_first_last(acct)[0].lower() == wanted_first]
    if not by_first:
        return None, "missing"
    if len(by_first) == 1:
        return by_first[0][0], ""
    if len(tokens) >= 2:
        wanted_last = tokens[1].lower()
        exact = [(key, acct) for key, acct in by_first
                if _account_first_last(acct)[1].lower() == wanted_last]
        if len(exact) == 1:
            return exact[0][0], ""
    return None, "ambiguous"


@dataclass(frozen=True)
class Name:
    """A tab name taken apart. `function` is None on the 5-token form — the
    L4 owner rows, where there is no department to address, AND every
    LinkedIn (`li/...`) name, which never carries a function at all.
    `channel`/`note` default to the email shape so nothing that already
    builds a `Name` by hand has to change."""
    approach: str
    function: str | None
    level: str
    persona: str
    size: str
    use_case: str
    channel: str = CHANNEL_EMAIL
    note: str | None = None


def parse_name(name: str) -> tuple[Name | None, str]:
    """`(Name, "")` or `(None, why)`.

    Two grammars, disambiguated by the first token: `li/<approach>/<level>/
    <persona>/<note-flag>` (5 tokens, LinkedIn) when the first token is
    literally `li`; otherwise the email grammar,
    `approach/[function/]level/persona/size/use-case` — 6 tokens, or 5 when
    the row has no function — UNCHANGED, byte-identical to before this
    function learned the LinkedIn form. Strict on purpose either way: a
    name that doesn't parse cannot be matched to a campaign, cloned from a
    sibling, or routed to, so it stops at the door rather than
    half-working downstream."""
    raw = (name or "").strip()
    if not raw:
        return None, "empty name"
    tokens = raw.split("/")
    if tokens and tokens[0] == "li":
        if len(tokens) != 5:
            return None, f"{len(tokens)} slash tokens, want 5 for a li/ name"
        if any(not t.strip() for t in tokens):
            return None, "an empty token"
        _, approach, level, persona, note_flag = tokens
        if approach not in APPROACHES:
            return None, f"approach {approach!r} not in {APPROACHES}"
        if level not in LEVELS:
            return None, f"level {level!r} not in {LEVELS}"
        if not TOKEN_RE.match(persona):
            return None, f"persona {persona!r} is not a single bare token"
        if note_flag not in NOTE_FLAGS:
            return None, f"note-flag {note_flag!r} not in {NOTE_FLAGS}"
        return Name(approach=approach, function=None, level=level, persona=persona,
                   size="", use_case=approach, channel=CHANNEL_LINKEDIN,
                   note=note_flag), ""
    if len(tokens) not in (5, 6):
        return None, f"{len(tokens)} slash tokens, want 5 or 6"
    if any(not t.strip() for t in tokens):
        return None, "an empty token"
    if len(tokens) == 6:
        approach, function, level, persona, size, use_case = tokens
    else:
        approach, level, persona, size, use_case = tokens
        function = None
    if approach not in APPROACHES:
        return None, f"approach {approach!r} not in {APPROACHES}"
    if function is not None and function not in FUNCTIONS:
        return None, f"function {function!r} not in {FUNCTIONS}"
    if level not in LEVELS:
        return None, f"level {level!r} not in {LEVELS}"
    if not TOKEN_RE.match(persona):
        return None, f"persona {persona!r} is not a single bare token"
    if not SIZE_RE.match(size):
        return None, f"size {size!r} is not like 11-250"
    if not TOKEN_RE.match(use_case):
        return None, f"use-case {use_case!r} is not a single bare token"
    return Name(approach, function, level, persona, size, use_case), ""


# ────────────────────────────────────────────────────────────────── rows

@dataclass
class TabRow:
    """One non-blank row of the Campaigns tab, with the sheet row number it
    came from — that number is half its identity in the ledger and the exact
    cell an adopted or created id is written back into.

    `campaign_id` always holds the AUTHORITATIVE id for the provider THIS RUN
    is reconciling — column B on Instantly, column K on Smartlead.
    `instantly_id` is always column B regardless of provider, READ ONLY,
    reporting only — it is never the field routing or matching reads.
    """
    row: int
    name: str
    campaign_id: str
    required_vars: tuple[str, ...]
    live: str
    parts: Name | None = None
    instantly_id: str = ""
    channel: str = ""    # column L, verbatim — see `row_channel` for the blank -> Email rule
    seat: str = ""       # column N, verbatim — the seat owner's first name, heyreach only

    @property
    def ledger_id(self) -> str:
        # Row number + name: a stopped row must be findable in the sheet by a
        # human reading the report, and two rows may legitimately carry the
        # same name long enough to be caught as `table:duplicate_name`.
        return f"row{self.row}:{self.name}"


def _cell(cells: list[str], index: int) -> str:
    """Trailing empty cells come back missing, not empty, from the Sheets
    API — a short row is a normal row."""
    return (cells[index] if index < len(cells) else "").strip()


def _split_vars(raw: str) -> tuple[str, ...]:
    """`"firstName, location"` -> `("firstName", "location")`. `-` is the
    tab's way of writing "none", not a variable called dash."""
    out = []
    for token in (raw or "").split(","):
        token = token.strip()
        if token and token != "-":
            out.append(token)
    return tuple(out)


def tab_rows(grid: list[list[str]], *, id_index: int = COL_ID) -> tuple[list[TabRow], int]:
    """`(rows, blank_row_count)` from a raw cell grid whose first row is the
    header. Blank rows are the tab's lane separators and are not rows — they
    never arrive anywhere, so they can never go missing either.

    `id_index` selects which column is THIS run's authoritative id (column B
    by default, matching every existing caller); column B is always ALSO
    captured into `TabRow.instantly_id` regardless, since that column never
    stops being readable history.
    """
    rows: list[TabRow] = []
    blanks = 0
    for index, cells in enumerate(grid, start=1):
        if index == 1:
            continue  # the header
        if not any((c or "").strip() for c in cells):
            blanks += 1
            continue
        rows.append(TabRow(
            row=index,
            name=_cell(cells, COL_NAME),
            campaign_id=_cell(cells, id_index),
            instantly_id=_cell(cells, COL_ID),
            required_vars=_split_vars(_cell(cells, COL_VARS)),
            live=_cell(cells, COL_LIVE),
            channel=_cell(cells, COL_CHANNEL),
            seat=_cell(cells, COL_SEAT),
        ))
    return rows, blanks


def tab_campaign_ids(rows: list[TabRow]) -> dict[str, str]:
    """`{id: tab name}`, in tab order, first row wins a shared id.

    Exposed so `instantly_setup.PM_CAMPAIGNS` and the leads-cleanup keep-list
    can take the tab as their id source instead of a hardcoded dict. Nothing
    is wired to it yet — the tab has to reconcile clean first.
    """
    out: dict[str, str] = {}
    for row in rows:
        if row.campaign_id and row.campaign_id not in out:
            out[row.campaign_id] = row.name
    return out


# ───────────────────────────────────────────────────────── reading the tab

def _run(args: list[str]) -> str:
    proc = subprocess.run(args, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{args[0]} exited {proc.returncode}: "
                           f"{(proc.stderr or proc.stdout)[:300]}")
    return proc.stdout


def parse_tab_payload(payload: str) -> list[list[str]]:
    """The helper prints either a bare list of rows or `{"values": rows}`
    depending on which path it took; both are the same grid."""
    data = json.loads(payload)
    if isinstance(data, dict):
        data = data.get("values") or []
    return [[("" if c is None else str(c)) for c in row] for row in data]


def read_tab(sheet_id: str = SHEET_ID, rng: str = TAB_RANGE) -> list[list[str]]:
    """The live tab, read as crm@naironai.com through `~/bin/gsheets` — the
    only sanctioned Google credential (memory: gsheets crm@ helper)."""
    return parse_tab_payload(_run([GSHEETS, "get", sheet_id, rng]))


def read_fixture(path: str | Path) -> list[list[str]]:
    """The same grid from a CSV with the same columns, so `--selftest` never
    needs the sheet."""
    with open(path, newline="") as f:
        return [list(row) for row in csv.reader(f)]


def write_id_cell(sheet_id: str, row_number: int, value: str, *,
                  column: str = ID_COLUMN) -> None:
    """Write one value into one cell of one row. A single-cell range on
    purpose: `live` cannot be inside it whatever `column` is, so no write
    here can ever flip a campaign live by accident. Used for both a row's id
    cell and (rarely, and only with a human's explicit opt-in) a header
    cell — `main()` is the only caller that ever passes `row_number=1`."""
    rng = f"'{TAB}'!{column}{row_number}"
    _run([GSHEETS, "update", sheet_id, rng, json.dumps([[value]])])


def refuse_unknown_header(current: str, expected: str, column: str) -> str | None:
    """Guards an id column's header before anything is ever written under
    `--apply`: `None` means it is blank or already says `expected` (safe to
    (re)write); a string is the refusal message and the run must stop, exit
    2 — never overwrite a column a human is using for something else.
    `refuse_unknown_k1`/`refuse_unknown_m1` are thin wrappers over this for
    their own column, kept as named functions since existing tests and
    `main()` already call them by name."""
    if current and current != expected:
        return (f"column {column}1 already holds {current!r}, not "
                f"{expected!r} — refusing to overwrite an unknown column")
    return None


def refuse_unknown_k1(current: str) -> str | None:
    return refuse_unknown_header(current, SMARTLEAD_ID_HEADER, SMARTLEAD_ID_COLUMN)


def refuse_unknown_m1(current: str) -> str | None:
    return refuse_unknown_header(current, HEYREACH_ID_HEADER, HEYREACH_ID_COLUMN)


def linkedin_approval_gate(rows: list["TabRow"], specs: dict[str, "copy_doc.LinkedInSpec"],
                          *, confirm_copy_approved: bool = False
                          ) -> tuple[list[str], list[str]]:
    """`--apply`'s approval gate for heyreach, factored out of `main()` so
    it has its own `--selftest` coverage (WPL3 review fix, 2026-09-17 —
    this logic used to live inline in `main()`, untested, which is exactly
    how a gate that could never be satisfied shipped past 223 checks).

    Two states hide behind `spec.approved is not True`, and they are NOT
    the same thing:

    - `rejected`: no section at all, OR a section explicitly marked
      `Approve: changes` (or anything but `yes`). A real rejection
      signal — every name here always blocks the run, `confirm_copy_approved`
      or not.
    - `unmarked`: a section exists but carries no `Approve:` line in THIS
      file. `copy_doc.LINKEDIN_COPY_DOC`'s own doc says the marker lives
      in "the companion Google Doc", and decisions.md 2026-09-16 18:16
      puts the actual approval there too — a doc this package has no
      Google Docs integration to read. Left unconditional, this state can
      never self-clear: the gate would refuse `--apply` forever no matter
      how many times the real approval happens. `confirm_copy_approved`
      is the operator's explicit attestation, after checking that Google
      Doc, that this batch is done — it empties `unmarked`'s block on the
      run but has zero effect on `rejected`.

    Returns `(rejected, unmarked)`, both name lists, in `rows` order.
    """
    rejected: list[str] = []
    unmarked: list[str] = []
    for row in rows:
        spec = specs.get(row.name)
        if spec is None or spec.approved is False:
            rejected.append(row.name)
        elif spec.approved is None:
            unmarked.append(row.name)
    if confirm_copy_approved:
        unmarked = []
    return rejected, unmarked


# ──────────────────────────────────────────────────────────── stage: table

def table_stage(stage, rows: list[TabRow], *, provider_name: str = "instantly") -> list[TabRow]:
    """Every non-blank row arrives; a row survives with a parsed name, a
    name no earlier row already used, and (heyreach only) a name no longer
    than `HEYREACH_NAME_MAX`. `provider_name` defaults to `"instantly"` so
    every existing caller's behaviour is unchanged — the length check never
    fires unless the heyreach path is actually running, and by the time
    this stage runs the channel filter has already made that the only rows
    it will ever see anyway."""
    stage.arrive(rows)
    survivors: list[TabRow] = []
    first_seen: dict[str, int] = {}
    for row in rows:
        parts, why = parse_name(row.name)
        if parts is None:
            stage.stop(row, "table:bad_name", why)
            continue
        if provider_name == "heyreach" and len(row.name) > HEYREACH_NAME_MAX:
            stage.stop(row, "table:name_too_long",
                      f"{len(row.name)} chars, HeyReach caps a campaign name at "
                      f"{HEYREACH_NAME_MAX}")
            continue
        if provider_name == "heyreach" and is_row_live(row) and not (row.seat or "").strip():
            stage.stop(row, "table:seat_required",
                      "live LinkedIn row names no seat in column N")
            continue
        earlier = first_seen.get(row.name)
        if earlier is not None:
            stage.stop(row, "table:duplicate_name", f"first on row {earlier}")
            continue
        first_seen[row.name] = row.row
        row.parts = parts
        stage.pass_on(row)
        survivors.append(row)
    return survivors


# ──────────────────────────────────────────────────────────── the check view

@dataclass(frozen=True)
class CheckView:
    """One provider-agnostic currency the `check` stage judges — built from a
    fat Instantly dict OR a fanned-out Smartlead read, never both at once, so
    `judge_check`/`plan`/`orphans_stage` never learn which vendor is behind
    a row."""
    id: str
    name: str
    status: object                 # vendor-shaped, reporting only (the orphan line)
    copy_blob: str                 # what COPY_PENDING and VAR_RE are scanned over
    step_count: int
    bcc: tuple[str, ...]           # lowercased
    text_only: bool
    senders: tuple[str, ...]       # lowercased; empty means no pool assigned
    raw: dict
    steps: tuple[Step, ...] = ()   # smartlead only — the structured per-variant
                                    # read `judge_check` diffs against a spec's
                                    # `_expected_smartlead_steps` for
                                    # `check:variants_mismatch`. Empty on
                                    # Instantly (`view_from_instantly` never
                                    # sets it): that check only ever runs
                                    # `provider_name == "smartlead"`.


def view_from_instantly(raw: dict) -> CheckView:
    """`copy_blob` MUST stay `json.dumps(raw.get("sequences") or [])` — that
    exact expression is what today's verdicts are computed from, and this
    function must never move them by one character."""
    sequences = raw.get("sequences") or []
    steps = ((sequences[0].get("steps") if sequences else None) or [])
    return CheckView(
        id=raw.get("id") or "",
        name=raw.get("name") or "",
        status=raw.get("status"),
        copy_blob=json.dumps(raw.get("sequences") or []),
        step_count=len(steps),
        bcc=tuple((e or "").strip().lower() for e in (raw.get("bcc_list") or [])),
        text_only=raw.get("text_only") is True,
        senders=tuple((e or "").strip().lower() for e in (raw.get("email_list") or [])),
        raw=raw,
    )


def view_from_smartlead(c: Campaign) -> CheckView:
    return CheckView(
        id=c.id,
        name=c.name or "",
        status=c.status,
        copy_blob=json.dumps([[s.delay_after_days, [[v.subject, v.body] for v in s.variants]]
                              for s in c.steps]),
        step_count=len(c.steps),
        bcc=tuple((e or "").strip().lower() for e in c.bcc),
        text_only=bool(c.text_only),
        senders=tuple((e or "").strip().lower() for e in c.senders),
        raw=c.raw,
        steps=c.steps,
    )


# ─────────────────────────────────────────────────── heyreach: flat <-> tree

# This package speaks only `provider.Step`/`Variant` — the branching tree
# HeyReach's own sequence actually is lives entirely inside `heyreach.py`
# (WPL1). LinkedIn has no subject line, so `Variant.subject` carries the
# NODE KIND instead (request vs message); exactly one variant per step,
# always — HeyReach has no A/B split at the message-node level the way
# Instantly/Smartlead do.
HEYREACH_REQUEST_KIND = "connection_request"
HEYREACH_MESSAGE_KIND = "message"

# The `{{token}}` <-> HeyReach's single-brace `{token}` rewrite happens
# inside heyreach.py on BOTH write and read (per the WPL3/WPL1 contract) —
# this package never writes single-brace copy itself. `canonical_tokens`
# exists only so a COMPARISON (`_sequence_mismatch`, `view_from_heyreach`'s
# `copy_blob`) can treat the two spellings as equal without this package
# ever producing single-brace text of its own.
_SINGLE_VAR_RE = re.compile(r"(?<!\{)\{([A-Za-z0-9_]+)\}(?!\})")


def canonical_tokens(text: str) -> str:
    """`{first_name}` -> `{{first_name}}`, but ONLY for names in
    `copy_doc.LINKEDIN_KNOWN_TOKENS` — so a prose `{word}` that happens to
    use single braces for some unrelated reason is never a token this
    system knows, and survives untouched rather than being silently
    mangled by a comparison helper."""
    def _sub(m: re.Match) -> str:
        name = m.group(1)
        return "{{" + name + "}}" if name in copy_doc.LINKEDIN_KNOWN_TOKENS else m.group(0)
    return _SINGLE_VAR_RE.sub(_sub, text)


def _expected_heyreach_steps(spec: "copy_doc.LinkedInSpec") -> tuple[Step, ...]:
    """One `Step` per `LinkedInMessage`, in doc order (request first, then
    message 1..n) — `m.delay_after_days` is already OUR after-semantics
    verbatim from `copy_doc`, so no inversion happens here, unlike
    Smartlead's before/after boundary."""
    steps: list[Step] = []
    for m in spec.messages:
        kind = (HEYREACH_REQUEST_KIND if m.kind == copy_doc.LINKEDIN_REQUEST
               else HEYREACH_MESSAGE_KIND)
        steps.append(Step(delay_after_days=m.delay_after_days,
                          variants=(Variant(subject=kind, body=m.body),)))
    return tuple(steps)


def build_heyreach_config(spec: "copy_doc.LinkedInSpec",
                          account_ids: tuple[str, ...] = ()) -> dict:
    """The `CampaignConfig` dict `HeyReachProvider.create_campaign`
    consumes — `{"steps": [...]}` plus, when `account_ids` is non-empty,
    `{"account_ids": [...]}` — no `"status"` key, ever: a created campaign
    is left DRAFT for the go rows in loop-ledger.md.

    `account_ids` is REQUIRED by the live API (`LinkedInAccountIds`,
    confirmed 2026-09-17, `tools/ingest/runs/2026-09-17-wpl1-smoke-write.json`)
    — `create_campaign` 400s without it. The only caller, `apply_actions`,
    never invokes this with an empty `seats` tuple: it stops every todo row
    `apply:no_seats` and returns before reaching a single `create` first
    (see the seats guard at the top of that function), so the empty
    default here is a safe fallback for direct callers (tests), never the
    live create path."""
    config: dict = {"steps": list(_expected_heyreach_steps(spec))}
    if account_ids:
        config["account_ids"] = list(account_ids)
    return config


def _sequence_mismatch(expected: tuple[Step, ...],
                       actual: tuple[Step, ...]) -> tuple[str, bool]:
    """`("", normalised)` passes; otherwise a detail naming the FIRST
    difference: step count, then per step: delay, node kind
    (`variant.subject`), body. `normalised` is True only when the two
    sequences matched AFTER `canonical_tokens()` was applied to both
    sides — i.e. WPL1 stored the live copy with single-brace tokens and
    the raw strings would otherwise have disagreed."""
    if len(expected) != len(actual):
        return f"expected {len(expected)} step(s), campaign has {len(actual)}", False
    for i, (exp, act) in enumerate(zip(expected, actual), start=1):
        if exp.delay_after_days != act.delay_after_days:
            return (f"step {i}: expected delay {exp.delay_after_days}d, "
                    f"campaign has {act.delay_after_days}d", False)
        if len(exp.variants) != 1 or len(act.variants) != 1:
            return (f"step {i}: expected exactly 1 variant, campaign has "
                    f"{len(act.variants)}", False)
        # Node kind is compared only when the ACTUAL side actually carries
        # one: WPL1's real round trip (`heyreach.steps_from_sequence`) never
        # sets `Variant.subject` at all (position alone determines kind on
        # both sides — index 0 is always the request, by construction of
        # both `_expected_heyreach_steps` and the vendor's own tree shape),
        # so treating a blank actual subject as a mismatch would fail every
        # live campaign that ever existed. A future actual reader that DOES
        # carry a conflicting kind still gets caught.
        if act.variants[0].subject and exp.variants[0].subject != act.variants[0].subject:
            return (f"step {i}: expected node kind {exp.variants[0].subject!r}, "
                    f"campaign has {act.variants[0].subject!r}", False)
    if all(exp.variants[0].body == act.variants[0].body
          for exp, act in zip(expected, actual)):
        return "", False
    if all(canonical_tokens(exp.variants[0].body) == canonical_tokens(act.variants[0].body)
          for exp, act in zip(expected, actual)):
        return "", True
    for i, (exp, act) in enumerate(zip(expected, actual), start=1):
        if canonical_tokens(exp.variants[0].body) != canonical_tokens(act.variants[0].body):
            return f"step {i} ({exp.variants[0].subject}): body does not match the copy doc", False
    return "", False  # unreachable — the two all()s above are exhaustive


def view_from_heyreach(c: Campaign) -> CheckView:
    """`status` stays the vendor string (`raw["status"]`, e.g. DRAFT /
    IN_PROGRESS / FAILED) for reporting — `judge_check`'s heyreach branch
    is the only judge that reads it, and only to detect FAILED.
    `bcc`/`text_only` are forced to the values that make those two tests a
    no-op (`judge_check` never runs them for heyreach; forcing them here
    too means a stray future caller of this view can never be fooled into
    thinking HeyReach has either concept). `copy_blob` canonicalises every
    body so `VAR_RE`'s double-brace scan finds a HeyReach single-brace
    token exactly as if it had come back double-braced."""
    raw = c.raw or {}
    seats = c.senders or tuple(str(x) for x in (raw.get("campaignAccountIds") or ()))
    copy_blob = json.dumps([[s.delay_after_days,
                             [[v.subject, canonical_tokens(v.body)] for v in s.variants]]
                            for s in c.steps])
    return CheckView(
        id=c.id,
        name=c.name or "",
        status=raw.get("status") or c.status,
        copy_blob=copy_blob,
        step_count=len(c.steps),
        bcc=(),
        text_only=True,
        senders=tuple(str(s).strip().lower() for s in seats),
        raw=raw,
        steps=c.steps,
    )


def workspace_views(provider, provider_name: str) -> list[CheckView]:
    """The cheap workspace inventory — ONE list call. On Instantly,
    `campaigns_raw()` already carries sequences and senders (the full
    check-ready shape); on Smartlead, `campaigns()` is the bare list endpoint
    (id/name/status only, empty steps/senders by construction) because a
    Smartlead campaign read is four requests and the observed rate limit is
    200 per window — the richer per-row view for `check` is built separately,
    only for the ids rows actually resolve to (see `reconcile`). HeyReach's
    `campaigns()` is the same cheap shape, for the same reason — a full
    read costs a sequence fetch the list endpoint doesn't carry."""
    if provider_name == "smartlead":
        return [view_from_smartlead(c) for c in provider.campaigns()]
    if provider_name == "heyreach":
        return [view_from_heyreach(c) for c in provider.campaigns()]
    return [view_from_instantly(c) for c in provider.campaigns_raw()]


def expected_vars(row: TabRow, provider_name: str) -> tuple[str, ...]:
    """The tab's `required vars` are written in Instantly's spelling
    (`firstName`) on both email providers; on Smartlead the copy itself is
    renamed through `copy_doc.VAR_RENAMES` (`{{first_name}}`), so the
    comparison has to rename the tab's side too or every Smartlead row
    fails `check:vars_missing` on a spelling difference that isn't a
    defect. The LinkedIn tab cells are already snake_case, so running them
    through the same rename table is a harmless identity mapping — one
    branch stays one branch rather than growing a second copy of it."""
    if provider_name not in ("smartlead", "heyreach"):
        return row.required_vars
    return tuple(copy_doc.VAR_RENAMES.get(v, v) for v in row.required_vars)


# ──────────────────────────────────────────────────────────── stage: copy

COPY_PENDING = "COPY PENDING"
PLACEHOLDER_BODY = (
    "<div>COPY PENDING — content-lane copy is not approved yet; "
    "see context/strategy/content-campaign-copy-draft.md</div>"
)


def _placeholder_spec(spec: copy_doc.CampaignSpec) -> copy_doc.CampaignSpec:
    """The same literal `placeholder_sequences()` already uses on Instantly,
    wrapped as a `CampaignSpec` so `build_smartlead_config` never has to know
    a row is content-lane. `unmapped_tokens`/`unfillable_tokens` are reset:
    a synthetic body with no `{{...}}` in it can carry neither defect,
    whatever the real doc content happened to have."""
    placeholder_steps = (copy_doc.DocStep(
        delay_after_days=0,
        variants=(copy_doc.DocVariant(subject=COPY_PENDING, body=PLACEHOLDER_BODY),),
    ),)
    return dataclasses.replace(spec, steps=placeholder_steps, delays=(0,),
                               copy_pending=True, unmapped_tokens=(), unfillable_tokens=())


def copy_stage(stage, rows: list[TabRow], specs: dict[str, copy_doc.CampaignSpec], *,
              variant_policy: str = "all", content_copy: str = "doc",
              copy_doc_errors: dict[str, str] | None = None
              ) -> tuple[list[TabRow], list["Action"]]:
    """Smartlead only. Joins every table-surviving row to its copy-doc
    section by exact name and refuses anything that cannot become a real
    sequence — before a single API call is spent on it.

    `copy_doc_errors` is `copy_doc.parse_lenient`'s second return value: the
    name of every `### ` section that failed to parse, mapped to why. A row
    whose section is IN that dict gets `copy:malformed_section` (the doc has
    a section for it, but it's broken); a row that never had a section at
    all still gets `copy:no_section`. Without this the caller would have to
    use the strict, whole-doc-or-nothing `copy_doc.parse`, under which one
    malformed section among 35 refuses every single row (WP12 review,
    2026-09-15) — this stage is the one place that per-row refusal actually
    belongs.

    Refused rows come back as `Action(row, "stopped", stop="copy:...")`: the
    caller excludes them from `match`'s population but still folds them into
    `run.actions` so `check` arrives them too (they have no id, so they land
    on `check:missing_id` — exactly right, a row whose copy cannot be built
    is never created).
    """
    stage.arrive(rows)
    survivors: list[TabRow] = []
    refused: list[Action] = []
    copy_doc_errors = copy_doc_errors or {}

    for row in rows:
        spec = specs.get(row.name)
        if spec is None:
            if row.name in copy_doc_errors:
                detail = copy_doc_errors[row.name]
                stage.stop(row, "copy:malformed_section", detail)
                refused.append(Action(row, "stopped", stop="copy:malformed_section",
                                      detail=detail))
            else:
                detail = "no matching section in the copy doc"
                stage.stop(row, "copy:no_section", detail)
                refused.append(Action(row, "stopped", stop="copy:no_section", detail=detail))
            continue

        is_content = bool(row.parts and row.parts.approach == "content")
        if is_content and content_copy == "placeholder":
            # `--content-copy placeholder` restores today's Instantly
            # posture: content-lane copy is ignored regardless of what the
            # doc currently says, and the row is always refused for the
            # same literal reason. `doc` (the default) lets a row through
            # once Luka approves the doc and it stops carrying COPY PENDING.
            spec = _placeholder_spec(spec)

        # No `if not spec.steps:` guard here — `copy_doc._parse_steps`
        # guarantees at least one step with at least one variant or the
        # section never made it into `specs` at all (it raised, and lands
        # in `copy_doc_errors` above instead). See the `copy:no_steps`
        # removal note on `VOCABULARY` (WP12 review, 2026-09-15).

        multi_variant_steps = [s for s in spec.steps if len(s.variants) > 1]
        if multi_variant_steps and variant_policy == "refuse":
            detail = (f"{len(multi_variant_steps)} of {len(spec.steps)} step(s) carry more "
                      f"than one variant; smartlead rejects a multi-variant sequence write")
            stage.stop(row, "copy:multi_variant_unsupported", detail)
            refused.append(Action(row, "stopped", stop="copy:multi_variant_unsupported",
                                  detail=detail))
            continue

        if spec.copy_pending:
            detail = "the copy doc section still carries the COPY PENDING placeholder"
            stage.stop(row, "copy:copy_pending", detail)
            refused.append(Action(row, "stopped", stop="copy:copy_pending", detail=detail))
            continue

        if spec.unmapped_tokens:
            detail = ",".join(spec.unmapped_tokens)
            stage.stop(row, "copy:unmapped_variable", detail)
            refused.append(Action(row, "stopped", stop="copy:unmapped_variable", detail=detail))
            continue

        if spec.unfillable_tokens:
            # {{personalization}}: Attio has no attribute to fill it and the
            # defect is carried across unchanged, on purpose — never a stop,
            # never an invented value.
            stage.flag(row, "copy:unfillable_variable", ",".join(spec.unfillable_tokens))

        if spec.signature_stripped:
            # design §3.2 transformation (b): {{accountSignature}} was
            # dropped from this campaign's copy and never replaced — the
            # real `signature` is meant to land on each mailbox in WP13
            # (fleet.py), which this package cannot confirm or set (out of
            # WP12's scope). Informational only, never a stop — but no
            # longer silent (WP12 review finding, 2026-09-15): a run report
            # now names exactly which campaigns would send with no sign-off
            # until that mailbox-side signature is verified in place.
            stage.flag(row, "copy:signature_stripped",
                      "accountSignature dropped; confirm WP13 set a mailbox signature")

        if multi_variant_steps and variant_policy in ("first-only", "all"):
            # The required-variable check runs for BOTH surviving policies,
            # over whichever variants actually survive: `first-only` keeps
            # only variant 1 per step (truncating must not silently lose the
            # only occurrence of a required var — WP12 review, 2026-09-15:
            # measured against the live copy doc, 14 of 35 sales sections
            # use `{{location}}` only in variant 2); `all` (the default,
            # decisions.md 2026-09-15 23:40: copy stays verbatim, every
            # variant included) keeps every variant, so the "surviving" set
            # is the whole spec and this check can only ever catch a
            # required var the doc never used anywhere at all — a real
            # defect worth stopping at copy, not two stages later against a
            # live campaign this tool itself just built.
            if variant_policy == "first-only":
                surviving_variant_sets = [s.variants[:1] for s in spec.steps]
                dropped = [v.subject for s in multi_variant_steps for v in s.variants[1:]]
            else:
                surviving_variant_sets = [s.variants for s in spec.steps]
                dropped = []
            surviving_text = "\n".join(
                v.subject + "\n" + v.body
                for variants in surviving_variant_sets for v in variants
            )
            surviving_known, _, _ = copy_doc.scan_tokens(surviving_text)
            lost = [v for v in expected_vars(row, "smartlead") if v not in surviving_known]
            if lost:
                detail = (f"variant 1 alone does not cover required var(s) "
                          f"{', '.join(lost)}; --variant-policy first-only would create "
                          f"a campaign that can never pass check:vars_missing"
                          if variant_policy == "first-only" else
                          f"required var(s) {', '.join(lost)} appear in no variant of "
                          f"any step; the campaign this policy builds can never pass "
                          f"check:vars_missing")
                stage.stop(row, "copy:required_var_dropped", detail)
                refused.append(Action(row, "stopped", stop="copy:required_var_dropped",
                                      detail=detail))
                continue
            if dropped:
                stage.flag(row, "copy:variants_dropped", "; ".join(dropped))

        stage.pass_on(row)
        survivors.append(row)

    return survivors, refused


def linkedin_copy_stage(stage, rows: list[TabRow],
                        specs: dict[str, "copy_doc.LinkedInSpec"], *,
                        copy_doc_errors: dict[str, str] | None = None
                        ) -> tuple[list[TabRow], list["Action"]]:
    """HeyReach only. Mirrors `copy_stage`'s contract exactly, over the
    LinkedIn doc's `LinkedInSpec` shape instead of Smartlead's
    `CampaignSpec`: same ledger stage name (`"copy"`), same refusal
    contract (survivors plus `Action(row, "stopped", stop=...)` refusals
    the caller folds into `run.actions` so a refused row still reaches
    `check` and lands on `check:missing_id`/`check:upstream_refused`).

    No `--content-copy`/`--variant-policy` branch here at all — HeyReach's
    doc carries no config table and exactly one variant per step, always
    (the split test is two whole campaigns, note vs no-note, never an A/B
    inside one), so neither Smartlead-only concept applies.
    """
    stage.arrive(rows)
    survivors: list[TabRow] = []
    refused: list[Action] = []
    copy_doc_errors = copy_doc_errors or {}

    for row in rows:
        spec = specs.get(row.name)
        if spec is None:
            if row.name in copy_doc_errors:
                detail = copy_doc_errors[row.name]
                stage.stop(row, "copy:malformed_section", detail)
                refused.append(Action(row, "stopped", stop="copy:malformed_section",
                                      detail=detail))
            else:
                detail = "no matching section in the linkedin sequence doc"
                stage.stop(row, "copy:no_section", detail)
                refused.append(Action(row, "stopped", stop="copy:no_section", detail=detail))
            continue

        if spec.approved is False:
            detail = spec.approval_note
            stage.stop(row, "copy:not_approved", detail)
            refused.append(Action(row, "stopped", stop="copy:not_approved", detail=detail))
            continue

        # The row NAME'S note-flag (`li/.../note` or `.../no-note`) is the
        # actual A/B arm the planner and dispatch route by; `spec.has_note`
        # is what the copy doc's Request block actually contains. Nothing
        # compared the two before this check (WPL3 review fix, 2026-09-17)
        # -- a `/note` row whose Request block got blanked (or left as the
        # doc's own "(blank -- ...)" placeholder) passed clean, the later
        # `copy:no_note_request` flag below asserted the blank was
        # INTENDED (it names the arm off `spec.has_note` alone, never off
        # the row), and the campaign shipped a plain connection request --
        # silently killing the day-one note-vs-no-note split test
        # (decisions.md 2026-09-16 18:16) while the run still reported
        # routing 8 of 8. `row.parts` is set by `table_stage` on the real
        # pipeline; fall back to a fresh `parse_name` for a direct/unit
        # call that skipped that stage (a name that still fails to parse
        # here isn't this stage's problem -- `table_stage` is what stops
        # `table:bad_name` in production -- so the arm check is simply
        # skipped rather than raising).
        parts = row.parts if row.parts is not None else parse_name(row.name)[0]
        expected_has_note = None if parts is None else parts.note == "note"
        if expected_has_note is not None and expected_has_note != spec.has_note:
            detail = (f"row name is a {parts.note!r} row but the copy doc "
                      f"section {'has a request note' if spec.has_note else 'has a blank request'} "
                      f"({spec.note_chars} char note)")
            stage.stop(row, "copy:note_arm_mismatch", detail)
            refused.append(Action(row, "stopped", stop="copy:note_arm_mismatch", detail=detail))
            continue

        if len(spec.messages) < 2:
            detail = (f"{len(spec.messages)} message(s) parsed, need a request and "
                      f"at least Message 1")
            stage.stop(row, "copy:missing_message", detail)
            refused.append(Action(row, "stopped", stop="copy:missing_message", detail=detail))
            continue

        if spec.copy_pending:
            detail = "the linkedin sequence doc section still carries the COPY PENDING placeholder"
            stage.stop(row, "copy:copy_pending", detail)
            refused.append(Action(row, "stopped", stop="copy:copy_pending", detail=detail))
            continue

        if spec.unmapped_tokens:
            detail = ",".join(spec.unmapped_tokens)
            stage.stop(row, "copy:unmapped_variable", detail)
            refused.append(Action(row, "stopped", stop="copy:unmapped_variable", detail=detail))
            continue

        if spec.note_chars > copy_doc.LINKEDIN_NOTE_MAX:
            detail = (f"{spec.note_chars} chars, LinkedIn caps a connection note at "
                      f"{copy_doc.LINKEDIN_NOTE_MAX}")
            stage.stop(row, "copy:note_too_long", detail)
            refused.append(Action(row, "stopped", stop="copy:note_too_long", detail=detail))
            continue

        # Required vars: `expected_vars(row, "heyreach")` each must appear
        # as a literal `{{var}}` somewhere in the concatenated message
        # bodies (request included — a request-only var, like {{first_name}}
        # on the note arm, is a real and common shape in this doc).
        body_text = "\n".join(m.body for m in spec.messages)
        required = expected_vars(row, "heyreach")
        missing = [v for v in required if ("{{" + v + "}}") not in body_text]
        if missing:
            detail = ",".join(missing)
            stage.stop(row, "copy:required_var_dropped", detail)
            refused.append(Action(row, "stopped", stop="copy:required_var_dropped",
                                  detail=detail))
            continue

        if spec.unfillable_tokens:
            # Never a stop — same posture as the Smartlead path's
            # {{personalization}}: reported, never invented, never dropped.
            stage.flag(row, "copy:unfillable_variable", ",".join(spec.unfillable_tokens))

        if spec.approved is None:
            stage.flag(row, "copy:approval_unmarked", "no Approve: line yet")

        if spec.delays_defaulted:
            stage.flag(row, "copy:delay_defaulted",
                      f"defaults applied: {copy_doc.LINKEDIN_DEFAULT_DELAYS}")

        if not spec.has_note:
            # Names the A/B arm in the report — a blank request on the
            # `no-note` variant is the intended shape, not a missing one.
            stage.flag(row, "copy:no_note_request", "no-note arm; blank request is intended")

        stage.pass_on(row)
        survivors.append(row)

    return survivors, refused


# ──────────────────────────────────────────────────────────── stage: match

@dataclass
class Action:
    """What this run decided about one tab row, and why."""
    row: TabRow
    action: str                      # unchanged | rename | adopt | create | stopped
    campaign_id: str | None = None   # the campaign this row already resolves to
    current_name: str | None = None  # what the provider calls it today
    source_id: str | None = None     # (Instantly only) the campaign a `create` clones
    source_row: int | None = None
    source_why: str = ""
    stop: str | None = None          # match:id_not_found | match:no_source | copy:*
    detail: str = ""
    applied_id: str | None = None    # the id an apply actually produced
    flag: str | None = None          # match:adopted_by_name — informational, never a stop

    @property
    def effective_id(self) -> str:
        """The id the TAB holds after this run — the tab's own cell, unless
        the apply wrote one back.

        Deliberately not `self.campaign_id`: an `adopt` row has found its
        campaign but its id cell is still empty, and dispatch routes on that
        cell. Until the id is written the row does not route, so a dry run
        must report it as `check:missing_id` — what the apply would fix.
        """
        return self.applied_id or self.row.campaign_id or ""


def _find_source(row: TabRow, resolved: list[Action]) -> tuple[Action | None, str]:
    """Which existing campaign a new one is cloned from, by approach —
    INSTANTLY ONLY (there is no cloning on Smartlead; its copy comes from
    the copy doc, already validated by `copy_stage`):

    podcast / mentorship  the row of the same approach that has an id — the
                          four rows of a lane are one sequence, split only so
                          routing can name a level
    sales                 same use-case first (that IS the copy), any level or
                          persona; else the same function
    content               the sales campaign of the same function, for its
                          SETTINGS only — `build_create_body` throws its
                          sequences away

    First in tab order wins, so the answer never depends on dict ordering.
    """
    parts = row.parts
    assert parts is not None
    same_approach = [a for a in resolved if a.row.parts and a.row.parts.approach == parts.approach]
    if parts.approach in ("podcast", "mentorship"):
        if same_approach:
            return same_approach[0], f"same approach ({parts.approach})"
        return None, ""
    if parts.approach == "sales":
        same_use = [a for a in same_approach
                    if a.row.parts and a.row.parts.use_case == parts.use_case]
        if same_use:
            return same_use[0], f"same use-case ({parts.use_case})"
        same_fn = [a for a in same_approach
                   if a.row.parts and a.row.parts.function == parts.function]
        if same_fn:
            return same_fn[0], f"same function ({parts.function})"
        return None, ""
    if parts.approach == "content":
        sales_fn = [a for a in resolved
                    if a.row.parts and a.row.parts.approach == "sales"
                    and a.row.parts.function == parts.function]
        if sales_fn:
            return sales_fn[0], f"sales settings, same function ({parts.function})"
        return None, ""
    return None, ""


def _copy_driven(provider_name: str) -> bool:
    """Smartlead and heyreach both build a `create` row's copy from a doc
    (never a cloned sibling campaign), so both need `plan()`'s ambiguity-
    checked adopt-by-name branch (the live HeyReach workspace already
    holds look-alike campaigns, same reason WP12's Smartlead incident
    needed it) and both skip the Instantly clone-source pass entirely —
    `match:no_source` can never fire for either."""
    return provider_name in ("smartlead", "heyreach")


def plan(rows: list[TabRow], by_id: dict[str, CheckView],
         by_name: dict[str, CheckView], *, provider_name: str = "instantly",
         heyreach_accounts: dict[str, Account] | None = None) -> list[Action]:
    """One action per surviving row, in tab order. Pure — no client, no
    sheet — `heyreach_accounts` is an already-fetched `accounts()` snapshot
    (never fetched here), so the selftest still exercises the whole
    decision without a network call.

    Two passes, because a clone source has to be a campaign that really
    exists: pass one resolves every row that already points at a campaign,
    pass two hands each remaining Instantly `create` row a source from
    those. Smartlead never runs the second pass at all — its copy already
    came from `copy_stage`, so a `create` row needs no sibling to clone.

    An id written in the tab's id column always beats a name match: the id
    is a human statement, adoption is an inference. So a campaign some other
    row declares is never adopted out from under it, whatever the tab order.

    **Smartlead's empty-column-K adopt is ambiguity-checked** (WP12,
    2026-09-16, the 35-campaign incident: `--apply` created every campaign,
    then stopped every row on the schedule write before an id ever reached
    column K — a naive re-run would have created 35 duplicates). `by_name`
    itself can't tell an ambiguous name from a unique one: `reconcile()`
    builds it with `setdefault`, so a SECOND campaign sharing a name is
    invisible in that dict, first-in-workspace-order silently wins. Instead
    this counts every workspace campaign's name straight off `by_id`
    (unique by construction, one entry per real campaign) — exactly one
    match adopts (`match:adopted_by_name`, flagged, never a stop); more than
    one refuses the row `match:ambiguous_name` rather than guessing which
    campaign is really this row's; zero still creates, same as before. This
    branch runs only on the Smartlead path — Instantly's identical-looking
    generic adopt below is untouched, so its own tested behaviour cannot
    drift from this fix.
    """
    actions: list[Action] = []
    claimed: dict[str, TabRow] = {}
    declared = {row.campaign_id for row in rows if row.campaign_id}
    name_counts = Counter(v.name for v in by_id.values() if v.name)

    for row in rows:
        if provider_name == "heyreach" and heyreach_accounts is not None:
            seat_cell = (row.seat or "").strip()
            if seat_cell:
                _, seat_problem = resolve_seat_name(seat_cell, heyreach_accounts)
                if seat_problem == "ambiguous":
                    actions.append(Action(
                        row, "stopped", stop="match:seat_ambiguous",
                        detail=f"seat {seat_cell!r} matches more than one connected seat"))
                    continue
        cid = row.campaign_id
        if cid:
            owner = claimed.get(cid)
            if owner is not None:
                # A shared id is how the podcast and mentorship lanes are
                # written today: four rows, one campaign. The first row keeps
                # it; the rest become their own clones of it — unless a
                # campaign with this row's exact name already exists and no
                # row declares it, in which case it is adopted. Without that
                # check the second apply of 2026-09-15 re-created six clones
                # the first apply had already made (their ids never reached
                # the sheet because verification failed), leaving six empty
                # duplicates to delete by hand.
                existing = by_name.get(row.name)
                if existing is not None and existing.id not in declared \
                        and existing.id not in claimed:
                    claimed[existing.id] = row
                    actions.append(Action(row, "adopt", campaign_id=existing.id,
                                          current_name=row.name,
                                          source_why="exact name already exists; the id shared "
                                                     f"with row {owner.row} was never this row's"))
                    continue
                actions.append(Action(row, "create", source_id=cid, source_row=owner.row,
                                      source_why=f"clone of the id shared with row {owner.row}"))
                continue
            campaign = by_id.get(cid)
            if campaign is None:
                actions.append(Action(row, "stopped", stop="match:id_not_found", detail=cid))
                continue
            claimed[cid] = row
            current = campaign.name or ""
            if current == row.name:
                actions.append(Action(row, "unchanged", campaign_id=cid, current_name=current))
            else:
                actions.append(Action(row, "rename", campaign_id=cid, current_name=current))
            continue
        found = by_name.get(row.name)
        if _copy_driven(provider_name):
            count = name_counts.get(row.name, 0)
            if count > 1:
                actions.append(Action(
                    row, "stopped", stop="match:ambiguous_name",
                    detail=f"{count} smartlead campaigns are named {row.name!r}; "
                          f"refusing to guess which one this row is"))
                continue
            if (count == 1 and found and found.id and found.id not in claimed
                    and found.id not in declared):
                claimed[found.id] = row
                actions.append(Action(row, "adopt", campaign_id=found.id,
                                      current_name=row.name, flag="match:adopted_by_name"))
            else:
                actions.append(Action(row, "create"))
            continue
        if (found and found.id and found.id not in claimed
                and found.id not in declared):
            # The id was lost, not the campaign — adopt it back into the tab
            # rather than creating a duplicate. This is also how a create
            # whose sheet write-back failed heals itself on the next run.
            claimed[found.id] = row
            actions.append(Action(row, "adopt", campaign_id=found.id, current_name=row.name))
        else:
            actions.append(Action(row, "create"))

    if not _copy_driven(provider_name):
        resolved = [a for a in actions if a.campaign_id]
        for action in actions:
            if action.action != "create" or action.source_id is not None:
                continue
            source, why = _find_source(action.row, resolved)
            if source is None:
                action.action, action.stop = "stopped", "match:no_source"
                action.detail = f"nothing to clone for {action.row.parts.approach}"
                continue
            action.source_id, action.source_row, action.source_why = (
                source.campaign_id, source.row.row, why)
    return actions


def match_stage(stage, actions: list[Action]) -> list[Action]:
    """The ledger half of `plan`: every row arrives, every row passes with an
    action or stops with a reason. A row `plan()` marked with `.flag` (only
    `match:adopted_by_name` today) gets that flag on the ledger too, once it
    has passed — informational only, never changes the row's fate."""
    stage.arrive([a.row for a in actions])
    for a in actions:
        if a.stop:
            stage.stop(a.row, a.stop, a.detail)
        else:
            stage.pass_on(a.row)
            if a.flag:
                stage.flag(a.row, a.flag, a.detail)
    return [a for a in actions if not a.stop]


# ──────────────────────────────────────────────────────────── stage: apply

# Copied onto an Instantly clone, in this order. `status` is absent and must
# stay absent: a created campaign is a draft until a human activates it.
CLONED_FIELDS = (
    "campaign_schedule", "email_gap", "random_wait_max", "text_only",
    "email_list", "daily_limit", "stop_on_reply", "stop_on_auto_reply",
    "link_tracking", "open_tracking", "insert_unsubscribe_header",
    "bcc_list", "match_lead_esp",
)

# RESOLVED 2026-09-16 (tonight's live incident): §7 Q5 (0=Sunday vs
# 1=Monday) used to be treated as unresolved because Smartlead's docs
# "disagreed with themselves" and WP11's smoke only proved
# `days_of_the_week=[1]` round-trips, not which end of the week 0 lands on.
# Omitting the key on that theory is what actually broke tonight's
# `--apply`: Smartlead's schedule endpoint requires `days_of_the_week` on
# the SAME terms as `timezone` (confirmed live, `smartlead._post_full_
# schedule`'s docstring) — a fresh campaign has no existing schedule to
# inherit it from, so leaving it out doesn't fall back to "whatever
# Smartlead defaults an unset value to," it 400s the whole create before an
# id is ever written back. The official reference
# (https://api.smartlead.ai/reference/update-campaign-schedule, fetched
# 2026-09-16) documents the numbering in writing: "0=Sunday, 1=Monday, ...,
# 6=Saturday", with `[1, 2, 3, 4, 5]` given as its own Monday-Friday
# example — `smartlead.SMARTLEAD_WEEKDAYS_MON_FRI` is that exact tuple, the
# one place this numbering is written down. `build_smartlead_config`'s
# schedule now always carries it. The sibling posture in
# `instantly_setup.desired_schedule_smartlead` (WP13, out of this package's
# file list) is UNCHANGED by this fix and is now the one place still
# omitting the key on the old reasoning — flagged for whoever owns
# `instantly_setup.py` next, not silently re-guessed here.


def placeholder_sequences() -> list[dict]:
    """One step, no copy. Built from a literal and never from the source
    campaign, so real sales copy cannot leave a content campaign by accident
    — the content lane's copy is unapproved (decisions.md) and `check`
    refuses any campaign whose sequences still say COPY PENDING."""
    return [{"steps": [{
        "type": "email",
        "delay": 0,
        "delay_unit": "days",
        "variants": [{"subject": COPY_PENDING, "body": PLACEHOLDER_BODY,
                      "v_disabled": False}],
    }]}]


def _expected_smartlead_steps(spec: copy_doc.CampaignSpec, *,
                              variant_policy: str = "all") -> tuple[Step, ...]:
    """The `Step`s a create/set_sequence for `spec` sends (or ought to have
    sent) under `variant_policy` — shared by `build_smartlead_config` (what
    actually gets written) and `judge_check` (what a live campaign is
    compared against at `check`), so the two can never silently disagree on
    what "correct" means for a given policy.

    `all` (the default, decisions.md 2026-09-15 23:40: copy stays verbatim,
    every variant included) keeps every variant of every step, in document
    order — `SmartleadProvider._build_sequences_payload` writes them as
    `seq_variants` A/B/C... (proven live,
    `tools/ingest/runs/2026-09-15-smartlead-variant-probe.json`).
    `first-only` truncates a multi-variant step to variant 1 alone.
    `refuse` raises — this function is never meant to be called for a
    multi-variant step under `refuse`; `copy_stage` stops those rows first,
    but the raise stays as a guard for any other caller."""
    steps: list[Step] = []
    for i, s in enumerate(spec.steps):
        variants = tuple(s.variants)
        if len(variants) > 1:
            if variant_policy == "first-only":
                variants = variants[:1]
            elif variant_policy == "all":
                pass  # every variant, document order — nothing to trim
            else:
                raise ValueError(
                    f"_expected_smartlead_steps: step {i + 1} carries {len(variants)} "
                    f"variants under variant_policy={variant_policy!r}"
                )
        steps.append(Step(
            delay_after_days=spec.delays[i],
            variants=tuple(Variant(subject=v.subject, body=v.body) for v in variants),
        ))
    return tuple(steps)


def build_smartlead_config(spec: copy_doc.CampaignSpec, *,
                           variant_policy: str = "all") -> dict:
    """The `CampaignConfig` dict `SmartleadProvider.create_campaign` already
    consumes. Steps carry OUR after-semantics verbatim from `spec.delays` —
    the inversion into Smartlead's before-semantics happens exactly once,
    inside the provider (`to_smartlead_delays`); this function never calls
    it. No `"senders"` key (the doc records a sender COUNT, not addresses,
    and the pool is WP13's) and no `"status"` key, ever."""
    steps = list(_expected_smartlead_steps(spec, variant_policy=variant_policy))
    return {
        "steps": steps,
        "settings": {
            "send_as_plain_text": True,
            "track_settings": ["DONT_EMAIL_OPEN", "DONT_LINK_CLICK"],
            # Adopted mailbox-fleet plan: Smartlead's own ESP matching is a
            # PREFERENCE, not a hard filter — a surplus of non-matching
            # senders still sends once matched leads run out (this file's
            # own gotcha in CLAUDE.md's fleet section). `enable_ai_esp_
            # matching` is already a real `smartlead.SETTINGS_FIELDS`
            # member, so this rides through the exact same generic write/
            # verify path `send_as_plain_text` already does — the create
            # path's `settings_cfg` GET-back-and-`_write_verified` loop
            # (`smartlead.py`, `create_campaign`) and the adopt path's own
            # per-field diff (`apply_actions`'s `for field_name, desired in
            # config["settings"].items()`) both pick it up with no further
            # code change. `--apply` was never run for this change.
            "enable_ai_esp_matching": True,
        },
        "schedule": {
            "timezone": spec.timezone,
            # Always Monday-Friday — see the `# RESOLVED 2026-09-16` block
            # above this function. Smartlead's schedule endpoint requires
            # this key whenever there's no existing schedule to inherit it
            # from (a fresh create, or the empty-K adopt this incident
            # needs), and this repo's sending window is weekdays only.
            "days_of_the_week": list(smartlead.SMARTLEAD_WEEKDAYS_MON_FRI),
            "start_hour": spec.schedule_start,
            "end_hour": spec.schedule_end,
            "min_time_btw_emails": spec.email_gap,
            "max_new_leads_per_day": spec.daily_limit,
        },
    }


def build_create_body(name: str, source: dict | None, *, placeholder: bool,
                      spec: copy_doc.CampaignSpec | None = None,
                      variant_policy: str = "all") -> dict:
    """The POST body for a create. When `spec` is given (the Smartlead path)
    this delegates entirely to `build_smartlead_config`, forcing the same
    literal placeholder Instantly uses when `placeholder` is True. Otherwise
    (Instantly) it clones the source's sending configuration verbatim, as
    before. Delays on the Instantly clone are normalized to `[3, 5, 0]`-shape
    on the way out (`instantly_setup.target_delays`) so a clone can never
    inherit the `[0, 3, 5]` bug that sent two steps twenty minutes apart."""
    if spec is not None:
        effective = _placeholder_spec(spec) if placeholder else spec
        return build_smartlead_config(effective, variant_policy=variant_policy)

    body: dict = {"name": name}
    for field_name in CLONED_FIELDS:
        if field_name in source:
            body[field_name] = copy.deepcopy(source[field_name])
    if placeholder:
        body["sequences"] = placeholder_sequences()
    else:
        sequences = copy.deepcopy(source.get("sequences") or [])
        steps = (sequences or [{}])[0].get("steps") or []
        if steps:
            sequences = _replace_delays(sequences, target_delays(len(steps)))
        body["sequences"] = sequences
    body.pop("status", None)
    body.pop("id", None)
    return body


def _canonical_sequences(sequences: list[dict] | None) -> list:
    """What a sequence IS for verification: per step its delay and each
    variant's subject and body. Instantly decorates what it stores (adds
    `delay_unit`/`pre_delay_unit`, drops `v_disabled`), so a byte-for-byte
    compare fails on every create even when the copy is exactly right
    (first live apply, 2026-09-15: three content campaigns)."""
    out = []
    for seq in sequences or []:
        for step in seq.get("steps") or []:
            out.append((step.get("delay"),
                        [(v.get("subject"), v.get("body")) for v in step.get("variants") or []]))
    return out


def _verify_created(sent: dict, after: dict | None) -> list[str]:
    """Fields of the POST body the created campaign does not carry. Booleans
    compare as truthiness because Instantly omits a false flag from the
    read-back instead of echoing `false` (`stop_on_auto_reply`,
    `link_tracking` on 2026-09-15); sequences compare canonically."""
    if not after:
        return sorted(sent)
    bad: list[str] = []
    for field_name, value in sent.items():
        got = after.get(field_name)
        if field_name == "sequences":
            ok = _canonical_sequences(got) == _canonical_sequences(value)
        elif isinstance(value, bool):
            ok = bool(got) == value
        else:
            ok = got == value
        if not ok:
            bad.append(field_name)
    return bad


def _rejected_fields(error: str) -> list[str]:
    """Which cloned fields an API error names. Instantly's 400s quote the
    offending key, so a rejected field can be dropped and the create retried
    once instead of losing the whole campaign to one unsupported setting."""
    return [f for f in CLONED_FIELDS if f in error]


def _error_head(error: Exception) -> str:
    return str(error)[:300]


def _heyreach_problems(name: str, expected: tuple[Step, ...], live, *,
                       expected_seat: str | None = None) -> list[str]:
    """What every heyreach `apply_actions` branch checks before trusting a
    create/rename/adopt/unchanged write enough to touch column M — name,
    sequence (via `_sequence_mismatch`), and the seat. `live` is whatever
    `provider.campaign(cid)` just returned (a `Campaign`); `None` is its
    own problem, not an AttributeError.

    `expected_seat`, when given (a row that names one in column N), makes
    this an EXACT check — `live.senders` must equal exactly that one seat,
    dedicated-seat rule, decisions.md 2026-09-17 "Refinement" — instead of
    the older "at least one seat, whichever" reading a blank-seat-cell row
    still gets."""
    if live is None:
        return ["campaign vanished after the write"]
    problems: list[str] = []
    if (live.name or "") != name:
        problems.append(f"name mismatch: {live.name!r}")
    mismatch, _ = _sequence_mismatch(expected, live.steps)
    if mismatch:
        problems.append(f"sequence mismatch: {mismatch}")
    senders = {s.strip().lower() for s in live.senders}
    if expected_seat:
        if senders != {expected_seat}:
            problems.append(f"seat mismatch: expected {[expected_seat]!r}, "
                            f"campaign has {sorted(senders)!r}")
    elif not senders:
        problems.append("no seats assigned")
    return problems


def apply_actions(provider=None, actions: list[Action] | None = None, stage=None, *,
                  sheet_id: str = SHEET_ID, write_cell=write_id_cell,
                  log=None, client=None, provider_name: str = "instantly",
                  specs: dict | None = None,
                  variant_policy: str = "all",
                  incomplete: list[dict] | None = None,
                  live_views: dict[str, CheckView] | None = None,
                  heyreach_seat_ids: tuple[str, ...] = ()) -> None:
    """The only thing that writes. Rows that need no write (`unchanged`)
    never arrive on the email paths — this stage's population is exactly
    the work. HeyReach is the one exception: its `unchanged` rows DO
    arrive too, because every heyreach write below is conditional on a
    read-back diff rather than on the action label alone, so an idempotent
    re-run still has to look before deciding there is nothing to do.

    Order for a create is POST, verify, then the sheet write-back. If the
    write-back fails the campaign exists but the tab doesn't know it: the
    next run sees a row with no id and a campaign with its exact name, and
    adopts it. The duplicate this would otherwise create is what the `adopt`
    action exists to prevent.

    `client=` is a deprecated alias for `provider=`, kept for one wave
    (WP10 §2.9). No code path here ever calls `provider.activate()`,
    `add_lead()` or `pause_lead()`/`unsubscribe_lead()` for ANY provider —
    a created Smartlead OR HeyReach campaign is left DRAFTED for the go
    rows in loop-ledger.md.

    `live_views` (heyreach only) is the pre-apply `CheckView` per resolved
    id that `reconcile()` fetched before calling this — one
    `provider.campaign(cid)` per distinct id, reused here instead of a
    second fetch for the rename/adopt/unchanged branches' "before" read.
    """
    provider = provider if provider is not None else client
    if getattr(provider, "dry_run", False):
        # Writes go through provider methods directly, which do not honour a
        # dry-run flag on their own. Refuse rather than half-apply.
        raise RuntimeError("apply_actions needs a live client; this one is dry_run")
    todo_labels = ("rename", "adopt", "create", "unchanged") if provider_name == "heyreach" \
        else ("rename", "adopt", "create")
    todo = [a for a in actions if a.action in todo_labels]
    stage.arrive([a.row for a in todo])
    say = log or (lambda *_: None)
    column = id_column(provider_name)

    seats: tuple[str, ...] = ()
    accounts_map: dict[str, Account] = {}
    using_override = False
    if provider_name == "heyreach":
        # Fetched ONCE, before the loop — the live workspace has reported 0
        # seats before (research §3/§8, `tools/ingest/runs/2026-09-17-wpl1-
        # smoke-write.json`, q2: `li_account/GetAll` returned 0 while
        # campaign 502268 still names a real assigned seat), and at least
        # one connected seat is a go precondition (decisions.md), not
        # something this tool can wait out. `heyreach_seat_ids` is the
        # config path for exactly that gap — supplied by the caller
        # (`--heyreach-seats` / `HEYREACH_SEAT_IDS`, see `main()`), never
        # guessed at here: this module picks no seat id of its own, it
        # only accepts the ones an operator who has checked the HeyReach
        # UI hands it. `accounts_map` (the named-account snapshot) has no
        # equivalent in override mode — raw ids carry no first name to
        # resolve column N against, so `using_override` turns per-row
        # named-seat resolution off and every row falls back to the
        # blanket `seats` pool, exactly as before this feature existed.
        accounts_map = provider.accounts()
        seats = tuple(sorted(accounts_map))
        if not seats and heyreach_seat_ids:
            seats = tuple(sorted(heyreach_seat_ids))
            using_override = True
            say(f"li_account/GetAll returned 0 seats; using {len(seats)} "
                f"seat id(s) supplied via --heyreach-seats/HEYREACH_SEAT_IDS")

    for a in todo:
        row_seat_id: str | None = None
        if provider_name == "heyreach":
            seat_cell = (a.row.seat or "").strip()
            if seat_cell and not using_override:
                row_seat_id, seat_problem = resolve_seat_name(seat_cell, accounts_map)
                if seat_problem:
                    stage.stop(a.row, "apply:seat_missing",
                              f"seat {seat_cell!r} is {seat_problem} among currently "
                              f"connected seats")
                    continue
            account_ids = [row_seat_id] if row_seat_id else list(seats)
            if not account_ids:
                stage.stop(a.row, "apply:no_seats", "0 connected seats; nothing to assign")
                continue

        if provider_name == "heyreach" and a.action == "create":
            spec = (specs or {}).get(a.row.name)
            if spec is None:
                stage.stop(a.row, "apply:api_error",
                          "no copy spec for this row at apply time")
                continue
            expected = _expected_heyreach_steps(spec)
            try:
                campaign = provider.create_campaign(
                    a.row.name, build_heyreach_config(spec, account_ids=account_ids))
                # Always, even though `create_campaign` may already have
                # taken `config["steps"]` itself — belt and suspenders
                # against a create that silently didn't (WPL1 contract).
                provider.set_sequence(campaign.id, list(expected))
                provider.assign_accounts(campaign.id, list(account_ids))
                live = provider.campaign(campaign.id)
            except Exception as e:
                stage.stop(a.row, "apply:api_error", _error_head(e))
                continue
            problems = _heyreach_problems(a.row.name, expected, live,
                                          expected_seat=row_seat_id)
            if problems:
                cid = live.id if live is not None else campaign.id
                # DO NOT write column M — the next run adopts this
                # half-built campaign by name instead of duplicating it.
                stage.stop(a.row, "apply:incomplete_build", "; ".join(problems))
                if incomplete is not None:
                    incomplete.append({"row": a.row.row, "name": a.row.name, "id": cid,
                                       "problems": problems})
                continue
            try:
                write_cell(sheet_id, a.row.row, campaign.id, column=column)
            except Exception as e:
                stage.stop(a.row, "apply:sheet_write_failed", _error_head(e))
                continue
            a.applied_id = campaign.id
            stage.pass_on(a.row)
            say(f"created {campaign.id} as {a.row.name} (heyreach)")
            continue

        if provider_name == "heyreach" and a.action in ("rename", "adopt", "unchanged"):
            spec = (specs or {}).get(a.row.name)
            if spec is None:
                stage.stop(a.row, "apply:api_error",
                          "no copy spec for this row at apply time")
                continue
            cid = a.campaign_id
            view = (live_views or {}).get(cid)
            if view is None:
                try:
                    c = provider.campaign(cid)
                except Exception as e:
                    stage.stop(a.row, "apply:api_error", _error_head(e))
                    continue
                view = view_from_heyreach(c) if c is not None else None
            if view is None:
                stage.stop(a.row, "apply:api_error", f"campaign {cid} vanished")
                continue
            expected = _expected_heyreach_steps(spec)
            raw_status = str(view.status or "").strip().upper()
            running = raw_status in ("IN_PROGRESS", "STARTING")
            name_needed = (view.name or "") != a.row.name
            mismatch, _ = _sequence_mismatch(expected, view.steps)
            seq_needed = bool(mismatch)
            current_senders = {s.strip().lower() for s in view.senders}
            seats_needed = (current_senders != {row_seat_id} if row_seat_id
                           else not current_senders)
            if running and (name_needed or seq_needed):
                # HeyReach reverts an edited SCHEDULED/active campaign back
                # to DRAFT as a side effect of any settings/sequence call
                # (research §6/§9) — refuse rather than un-schedule a
                # campaign that's already sending.
                stage.stop(a.row, "apply:api_error",
                          "refusing to edit a running campaign (HeyReach reverts it to DRAFT)")
                continue
            try:
                if name_needed:
                    provider.rename_campaign(cid, a.row.name)
                if seq_needed:
                    provider.set_sequence(cid, list(expected))
                if seats_needed:
                    provider.assign_accounts(cid, list(account_ids))
            except Exception as e:
                stage.stop(a.row, "apply:api_error", _error_head(e))
                continue
            if a.action == "adopt":
                # The tab cell is empty (that's what made this an adopt) —
                # write the id whether or not anything else needed a write.
                try:
                    write_cell(sheet_id, a.row.row, cid, column=column)
                except Exception as e:
                    stage.stop(a.row, "apply:sheet_write_failed", _error_head(e))
                    continue
            try:
                after = provider.campaign(cid)
            except Exception as e:
                stage.stop(a.row, "apply:api_error", _error_head(e))
                continue
            problems = _heyreach_problems(a.row.name, expected, after,
                                          expected_seat=row_seat_id)
            if problems:
                stage.stop(a.row, "apply:incomplete_build", "; ".join(problems))
                if incomplete is not None:
                    incomplete.append({"row": a.row.row, "name": a.row.name, "id": cid,
                                       "problems": problems})
                continue
            a.applied_id = cid
            stage.pass_on(a.row)
            say(f"{a.action} {cid} (heyreach)"
                + ("" if (name_needed or seq_needed or seats_needed) else " — no changes needed"))
            continue

        if a.action == "rename":
            if provider_name == "smartlead":
                try:
                    provider.rename_campaign(a.campaign_id, a.row.name)
                except SmartleadRenameUnsupported as e:
                    # §7 Q1 fallback: degrade to a create under the tab name
                    # and let `orphans_stage` report the now-unreferenced old
                    # campaign. Never let this escape as an exception.
                    say(f"rename unsupported for {a.campaign_id} ({e}); creating "
                        f"{a.row.name!r} instead — {a.campaign_id} will report as an orphan")
                    a.action = "create"
                    a.source_id = None
                except Exception as e:
                    # Anything else — a `SmartleadError` off a 5xx, an
                    # exhausted 429 backoff, a urllib timeout — used to
                    # propagate straight out of `apply_actions`/`reconcile`/
                    # `main` with no run report ever written (WP12 review,
                    # 2026-09-15): this branch previously caught only
                    # `SmartleadRenameUnsupported`, unlike the Instantly
                    # branch just below, which has always caught `Exception`
                    # here. A row this happens to stops honestly instead of
                    # killing every row queued after it, ids already written
                    # for earlier rows included.
                    stage.stop(a.row, "apply:api_error", _error_head(e))
                    continue
                else:
                    a.applied_id = a.campaign_id
                    stage.pass_on(a.row)
                    say(f"renamed {a.campaign_id} -> {a.row.name}")
                    continue
            else:
                # The one sanctioned name write in the repo, through
                # `InstantlyProvider.rename_campaign` — never
                # `update_campaign`, which by convention never carries a
                # `name` key. `rename_campaign` also absorbs Instantly's
                # pause-on-any-PATCH behaviour on its own (`dispatch.py`'s
                # `_patch_and_recover`), so a rename that pauses an Active
                # campaign is repaired at the client, invisibly to this stage.
                try:
                    after = provider.rename_campaign(a.campaign_id, a.row.name)
                except Exception as e:
                    stage.stop(a.row, "apply:api_error", _error_head(e))
                    continue
                unverified = _verify_patch({"name": a.row.name},
                                           {"name": a.current_name}, after)
                if unverified:
                    stage.stop(a.row, "apply:verify_failed", ",".join(unverified))
                    continue
                a.applied_id = a.campaign_id
                stage.pass_on(a.row)
                say(f"renamed {a.campaign_id} -> {a.row.name}")
                continue

        if a.action == "adopt":
            if provider_name == "smartlead":
                # An adopted campaign may be the incident's half-built
                # survivor (sequences and settings landed, schedule never
                # did — the exact 2026-09-15 apply) or a fully-configured
                # one from an earlier clean run (the pre-existing adopt
                # case). Either way this gives it the REMAINING
                # configuration only, never a create: schedule (always —
                # cheap and idempotent, and the incident's campaigns have
                # none at all), settings fields the read-back shows
                # missing, and the sequence rewritten only if it doesn't
                # already match the copy doc. No senders/bcc/activate here
                # — WP13/WP15's job, unchanged.
                spec = (specs or {}).get(a.row.name)
                if spec is None:
                    stage.stop(a.row, "apply:api_error",
                              "no copy spec for this row at apply time")
                    continue
                try:
                    live = provider.campaign(a.campaign_id)
                except Exception as e:
                    stage.stop(a.row, "apply:api_error", _error_head(e))
                    continue
                if live is None:
                    stage.stop(a.row, "apply:api_error",
                              f"adopted campaign {a.campaign_id} vanished")
                    continue
                config = build_smartlead_config(spec, variant_policy=variant_policy)
                patch: dict = dict(config["schedule"])
                live_raw = live.raw or {}
                for field_name, desired in config["settings"].items():
                    if not smartlead._write_verified(desired, live_raw.get(field_name)):
                        patch[field_name] = desired
                try:
                    if patch:
                        result = provider.update_campaign(a.campaign_id, patch)
                        unverified = result.get("unverified") or []
                        if unverified:
                            stage.stop(a.row, "apply:verify_failed", ",".join(unverified))
                            continue
                    expected_steps = _expected_smartlead_steps(
                        spec, variant_policy=variant_policy)
                    if _variants_mismatch(expected_steps, live.steps):
                        provider.set_sequence(a.campaign_id, list(expected_steps))
                except Exception as e:
                    stage.stop(a.row, "apply:api_error", _error_head(e))
                    continue
                try:
                    write_cell(sheet_id, a.row.row, a.campaign_id, column=column)
                except Exception as e:
                    stage.stop(a.row, "apply:sheet_write_failed", _error_head(e))
                    continue
                a.applied_id = a.campaign_id
                stage.pass_on(a.row)
                say(f"adopted {a.campaign_id} into row {a.row.row} "
                    f"(smartlead, remaining config applied)")
                continue

            # Instantly: the campaign was already fully configured by this
            # tool's own earlier create — adopting purely reconnects the id.
            try:
                write_cell(sheet_id, a.row.row, a.campaign_id, column=column)
            except Exception as e:
                stage.stop(a.row, "apply:sheet_write_failed", _error_head(e))
                continue
            a.applied_id = a.campaign_id
            stage.pass_on(a.row)
            say(f"adopted {a.campaign_id} into row {a.row.row}")
            continue

        if provider_name == "smartlead":
            spec = (specs or {}).get(a.row.name)
            if spec is None:
                # Should not happen: `copy_stage` already refused any row
                # with no matching section before `match` ever saw it.
                stage.stop(a.row, "apply:api_error",
                          "no copy spec for this row at apply time")
                continue
            try:
                config = build_create_body(a.row.name, None, placeholder=False,
                                           spec=spec, variant_policy=variant_policy)
                campaign = provider.create_campaign(a.row.name, config)
            except SmartleadCreateIncomplete as e:
                # The campaign DOES exist, half-built. Do NOT write the id
                # back — the next run adopts it by name and `check:
                # incomplete_build` fires on it (the protection against a
                # partial create being silently adopted as done).
                stage.stop(a.row, "apply:incomplete_build",
                          f"{e.campaign_id}: {'; '.join(e.problems)}")
                if incomplete is not None:
                    incomplete.append({"row": a.row.row, "name": a.row.name,
                                       "id": e.campaign_id, "problems": list(e.problems)})
                continue
            except Exception as e:
                stage.stop(a.row, "apply:api_error", _error_head(e))
                continue
            try:
                write_cell(sheet_id, a.row.row, campaign.id, column=column)
            except Exception as e:
                stage.stop(a.row, "apply:sheet_write_failed", _error_head(e))
                continue
            a.applied_id = campaign.id
            stage.pass_on(a.row)
            say(f"created {campaign.id} as {a.row.name} (smartlead)")
            continue

        # create — clone an Instantly sibling's settings under the tab name.
        # RAW read: build_create_body/_verify_created below index the
        # campaign dict field by field (email_list, bcc_list, sequences,
        # ...), so this needs the vendor shape, not the normalised Campaign
        # dataclass.
        source = provider.campaign_raw(a.source_id)
        if source is None:
            stage.stop(a.row, "apply:api_error", f"clone source {a.source_id} vanished")
            continue
        placeholder = bool(a.row.parts and a.row.parts.approach == "content")
        body = build_create_body(a.row.name, source, placeholder=placeholder)
        try:
            created = provider._request("POST", "/campaigns", body)
        except Exception as e:
            dropped = _rejected_fields(_error_head(e))
            if not dropped:
                stage.stop(a.row, "apply:api_error", _error_head(e))
                continue
            say(f"create {a.row.name}: instantly rejected {dropped}, retrying without")
            body = {k: v for k, v in body.items() if k not in dropped}
            try:
                created = provider._request("POST", "/campaigns", body)
            except Exception as e2:
                stage.stop(a.row, "apply:api_error", _error_head(e2))
                continue
        new_id = (created or {}).get("id")
        if not new_id:
            stage.stop(a.row, "apply:api_error", "create returned no id")
            continue
        after = provider.campaign_raw(new_id)
        # Verify against what was SENT, not against the source: a content
        # campaign is meant to differ from its source, and every other field
        # was copied verbatim.
        unverified = _verify_created(body, after)
        if unverified:
            stage.stop(a.row, "apply:verify_failed", ",".join(unverified))
            continue
        try:
            write_cell(sheet_id, a.row.row, new_id, column=column)
        except Exception as e:
            stage.stop(a.row, "apply:sheet_write_failed", _error_head(e))
            continue
        a.applied_id = new_id
        stage.pass_on(a.row)
        say(f"created {new_id} as {a.row.name} (from {a.source_id})")


# ──────────────────────────────────────────────────────────── stage: check

def _variants_mismatch(expected: tuple[Step, ...], actual: tuple[Step, ...]) -> str:
    """`""` when `actual` (a live Smartlead read, via `view_from_smartlead`
    -> `assemble_campaign`'s `sequence_variants` parsing) structurally
    matches `expected` (`_expected_smartlead_steps(spec, variant_policy=…)`
    — the same shape `build_smartlead_config` sent); otherwise a detail
    string naming the first difference. A 2-variant step that reads back as
    two variants with the same subject/body passes; a dropped, added, or
    reworded variant — or a whole missing step — fails here."""
    if len(expected) != len(actual):
        return (f"expected {len(expected)} step(s) from the copy doc, "
                f"campaign has {len(actual)}")
    for i, (exp_step, act_step) in enumerate(zip(expected, actual), start=1):
        if exp_step.delay_after_days != act_step.delay_after_days:
            return (f"step {i}: expected delay {exp_step.delay_after_days}d, "
                    f"campaign has {act_step.delay_after_days}d")
        if len(exp_step.variants) != len(act_step.variants):
            return (f"step {i}: expected {len(exp_step.variants)} variant(s), "
                    f"campaign has {len(act_step.variants)}")
        for j, (ev, av) in enumerate(zip(exp_step.variants, act_step.variants)):
            if ev.subject != av.subject or ev.body != av.body:
                return (f"step {i} variant {smartlead._variant_label(j)}: "
                        f"subject/body does not match the copy doc")
    return ""


def judge_check(row: TabRow, cid: str, view: CheckView | None, shared_with: int | None,
                *, provider_name: str = "instantly",
                spec: copy_doc.CampaignSpec | None = None,
                variant_policy: str = "all",
                heyreach_accounts: dict[str, Account] | None = None) -> tuple[str, str]:
    """`(reason, detail)`; `("", "")` passes. First true reason wins, in
    IDENTITY-AND-CONTENT-FIRST order (fixed 2026-09-16, the routing/
    configured split — see `routing_verdict` and CLAUDE.md's "Two
    verdicts" note): does this row name one campaign, is it the right one,
    is it actually built, does its copy match the doc per variant, are the
    required variables present — and only THEN, last, is it configured to
    send. Every reason up to and including `check:vars_missing`/
    `check:variants_mismatch` says "this is not the campaign the tab
    thinks it is"; `check:not_configured` alone says "this is the right
    campaign, it just can't send mail yet" — which is exactly the
    distinction `routing_verdict` draws when it decides ROUTING vs
    CONFIGURED for a row.

    `spec`/`variant_policy` are smartlead-only and optional: when given (and
    `view.steps` is non-empty, i.e. a real per-id Smartlead read rather than
    the bare list endpoint's shape), the live campaign's steps/variants are
    diffed against what the copy doc says this row should carry — the
    check-stage half of the multi-variant round trip that `build_
    smartlead_config`/`SmartleadProvider.create_campaign`'s own read-back
    cover on the apply side. This diff now runs BEFORE the required-variable
    scan, not after: a copy mismatch is a content defect, not a variable
    defect, and should be diagnosed first."""
    label = _PROVIDER_LABEL.get(provider_name, provider_name)
    if not cid:
        return "check:missing_id", f"no {label} id in column {id_column(provider_name)}"
    if shared_with is not None:
        return "check:shared_id", f"{cid} also on row {shared_with}"
    if view is None:
        return "check:missing_id", f"id {cid} names no campaign"
    current = view.name or ""
    if current != row.name:
        return "check:name_mismatch", f"{label} calls it {current!r}"
    if view.step_count == 0:
        return "check:incomplete_build", "campaign exists with no sequence at all"
    blob = view.copy_blob
    if COPY_PENDING in blob:
        return "check:copy_pending", "sequences still carry the placeholder"
    if provider_name == "smartlead" and spec is not None and view.steps:
        expected_steps = _expected_smartlead_steps(spec, variant_policy=variant_policy)
        mismatch = _variants_mismatch(expected_steps, view.steps)
        if mismatch:
            return "check:variants_mismatch", mismatch
    if provider_name == "heyreach" and spec is not None:
        expected_steps = _expected_heyreach_steps(spec)
        mismatch, _normalised = _sequence_mismatch(expected_steps, view.steps)
        if mismatch:
            return "check:sequence_mismatch", mismatch
        status_str = str(view.status or "")
        if status_str.upper() == "FAILED" or status_str == "unhealthy":
            return "check:campaign_failed", f"heyreach status {status_str!r}"
    present = set(VAR_RE.findall(blob))
    missing = [v for v in expected_vars(row, provider_name) if v not in present]
    if missing:
        return "check:vars_missing", ",".join(missing)
    if provider_name == "heyreach":
        # No BCC / text_only / email_list on LinkedIn. A row that names a
        # seat in column N is held to the dedicated-seat rule (decisions.
        # md, 2026-09-17 "Refinement"): the live campaign's assigned
        # accounts must equal EXACTLY that one resolved seat — a ROUTING
        # defect either way (unresolvable name or wrong assignment), never
        # `_CONFIG_ONLY_REASON`. A row with no named seat (every LinkedIn
        # row before this column existed, or one not yet live) keeps the
        # older readiness-only reading: "the right campaign, no seat yet".
        seat_cell = (row.seat or "").strip()
        if seat_cell and heyreach_accounts:
            seat_id, seat_problem = resolve_seat_name(seat_cell, heyreach_accounts)
            if seat_problem:
                return ("check:seat_mismatch",
                       f"seat {seat_cell!r} is {seat_problem} among currently "
                       f"connected seats")
            if set(view.senders) != {seat_id}:
                return ("check:seat_mismatch",
                       f"expected seat {seat_id!r}, campaign carries "
                       f"{sorted(view.senders)!r}")
            return "", ""
        if not view.senders:
            return "check:not_configured", "no_seat_assigned"
        return "", ""
    # Configuration — last, deliberately. A row that reaches here is
    # already the right campaign with the right copy; whether it can
    # currently RECEIVE mail (senders/BCC/plain text) is a separate fact
    # `routing_verdict` never lets break the ROUTING verdict.
    problems = []
    if REQUIRED_BCC not in view.bcc:
        problems.append("bcc_list")
    if not view.text_only:
        problems.append("text_only")
    if not view.senders:
        problems.append("email_list")
    if problems:
        return "check:not_configured", ",".join(problems)
    return "", ""


def check_stage(stage, actions: list[Action], by_id: dict[str, CheckView], *,
                provider_name: str = "instantly",
                incomplete: list[dict] | None = None,
                specs: dict[str, copy_doc.CampaignSpec] | None = None,
                variant_policy: str = "all",
                heyreach_accounts: dict[str, Account] | None = None) -> list[dict]:
    """The routing outcome test. Every row that got past `table` arrives —
    including the ones `match` or `copy` stopped: usually a row that never
    resolved to a campaign is exactly a row that is not one campaign, but a
    `copy`-stage refusal is different — the row can still carry a stale id
    from an earlier, cleaner run, so it gets its own branch below rather
    than falling through to `judge_check`'s live-campaign read (see that
    branch's comment; WP12 review finding, 2026-09-15).

    `by_id` is CURRENT provider state: in a dry run that makes the check a
    list of what an apply would fix; after an apply it is the verdict.

    `specs`/`variant_policy` (smartlead only) are threaded through to
    `judge_check` for the per-variant `check:variants_mismatch` diff — the
    same copy-doc specs and run-wide policy `copy`/`apply` already used, so
    `check` never judges a row against a different idea of "correct" than
    what this run itself tried to build.
    """
    stage.arrive([a.row for a in actions])
    owner: dict[str, int] = {}
    incomplete_by_row = {d["row"]: d for d in (incomplete or [])}
    results: list[dict] = []
    for a in actions:
        cid = a.effective_id
        shared_with = None
        if cid:
            first = owner.setdefault(cid, a.row.row)
            if first != a.row.row:
                shared_with = first
        if cid and a.stop and a.stop.startswith("copy:"):
            # This run's `copy` stage already refused this row (Smartlead
            # only — COPY PENDING, an unmapped variable, an unsupported
            # multi-variant step) yet the tab's id column still holds an id
            # from an earlier run. Unlike a `match` stop (where the id
            # itself fails to resolve to a live campaign, so `judge_check`
            # already reports it missing below), a copy-stage refusal says
            # nothing about whether the LIVE campaign happens to look fine
            # right now — it says this run does not trust the row's copy.
            # Letting `judge_check` inspect the live campaign anyway would
            # silently override that refusal (WP12 review finding,
            # 2026-09-15): a row refused `copy:copy_pending` or
            # `copy:unmapped_variable` with a stale id could report
            # `check: pass` and stay routable. A refused row is never pass.
            reason = "check:upstream_refused"
            detail = f"refused at copy this run ({a.stop}): {a.detail}".strip()
        elif not cid and a.row.row in incomplete_by_row:
            # This run's own apply half-built a campaign for this row and
            # deliberately never wrote its id back — this is more
            # informative than the generic "missing" every other
            # never-attempted row would report.
            d = incomplete_by_row[a.row.row]
            reason = "check:incomplete_build"
            detail = f"{d['id']}: " + "; ".join(d.get("problems") or [])
        else:
            view = by_id.get(cid) if cid else None
            spec = (specs or {}).get(a.row.name)
            reason, detail = judge_check(a.row, cid, view, shared_with,
                                        provider_name=provider_name,
                                        spec=spec, variant_policy=variant_policy,
                                        heyreach_accounts=heyreach_accounts)
        if reason:
            stage.stop(a.row, reason, detail)
        else:
            stage.pass_on(a.row)
            if provider_name == "heyreach" and cid:
                # Informational only: WPL1 stores single-brace tokens, so a
                # row that passed only after `_sequence_mismatch` folded
                # both sides through `canonical_tokens()` is worth a note
                # even though it's a correct pass.
                flag_view = by_id.get(cid)
                flag_spec = (specs or {}).get(a.row.name)
                if flag_view is not None and flag_spec is not None:
                    _, normalised = _sequence_mismatch(
                        _expected_heyreach_steps(flag_spec), flag_view.steps)
                    if normalised:
                        stage.flag(a.row, "check:token_syntax_normalised", "")
        results.append({"row": a.row.row, "name": a.row.name, "id": cid,
                        "reason": reason, "detail": detail})
    return results


# Any provider — `check:not_configured` is the one stop `judge_check`
# produces that says "this is the right campaign, it just can't send yet"
# rather than "this is not one correctly named campaign". Everything else
# in `VOCABULARY["check"]` is a routing defect.
_CONFIG_ONLY_REASON = "check:not_configured"


def routing_verdict(checks: list[dict]) -> dict[str, dict]:
    """Two verdicts over the same `check` stage results, not one — the
    conflation this function exists to undo (2026-09-16). `wp12-verify-
    adopt` printed `ROUTING TEST FAILED: 35 of 35` when all 35 tab rows
    were in fact one correctly named campaign apiece, with real matching
    copy — the only thing missing was senders, a `check:not_configured`
    stop, which is a READINESS fact, not a ROUTING fact.

        ROUTING     is this tab row one campaign, correctly named, with
                    copy that matches the doc? `check:not_configured`
                    alone does not fail this — every other `check:*`
                    reason does.
        CONFIGURED  can it also currently receive mail (senders, BCC,
                    plain text, schedule)? A full pass (`reason == ""`)
                    is the only thing that satisfies this — the same bar
                    `run.failed_checks` always used.

    Returns `{"routing": {...}, "configured": {...}}`, each
    `{"passed", "total", "reasons"}` — `reasons` is a `{code: count}` map
    of the stop reasons that counted against THAT verdict, so a
    `check:not_configured` row shows up under `configured.reasons` and
    never under `routing.reasons`."""
    total = len(checks)
    routing_reasons = Counter(c["reason"] for c in checks
                              if c["reason"] and c["reason"] != _CONFIG_ONLY_REASON)
    configured_reasons = Counter(c["reason"] for c in checks if c["reason"])
    routing_failed = sum(routing_reasons.values())
    configured_failed = sum(configured_reasons.values())
    return {
        "routing": {"passed": total - routing_failed, "total": total,
                   "reasons": dict(routing_reasons)},
        "configured": {"passed": total - configured_failed, "total": total,
                       "reasons": dict(configured_reasons)},
    }


def verdict_exit_code(verdict: dict[str, dict], *, routing_only: bool,
                      balanced: bool = True) -> int:
    """0 only when the chosen verdict fully passed AND the ledger balanced
    — an unbalanced ledger is a defect in the tool itself, not a routing or
    configuration fact, and fails either verdict. `routing_only=True` is
    `--routing-only`'s exit code for the e2e test: it never fails on a bare
    `check:not_configured`, the whole reason this function exists."""
    v = verdict["routing"] if routing_only else verdict["configured"]
    return 0 if (balanced and v["passed"] == v["total"]) else 1


# ────────────────────────────────────────────────────────── stage: orphans

# A `/` alone is not a routing claim: the old niche lists carry a `DONE/`
# status marker ("DONE/ PM company list") and were false orphans on the first
# live dry run (2026-09-15). A lane name starts with one of the four
# approaches, or one of the pre-tab prefixes the ten original campaigns wore.
LANE_FIRST_TOKENS = frozenset({"sales", "podcast", "mentorship", "content",
                               "Ops", "Leasing", "Maintenance", "PM", "li"})


def _looks_like_lane(name: str) -> bool:
    return "/" in name and name.split("/", 1)[0].strip() in LANE_FIRST_TOKENS


def orphans_stage(stage, campaigns: list[CheckView], tab_ids: set[str]) -> tuple[list[dict], int]:
    """`(orphans, ignored)`. A campaign whose name carries a `/` is claiming
    to be a routing row; if the tab doesn't know its id, one of the two is
    wrong and a person could be routed into it by name alone. Reported,
    never deleted — this tool has no delete path.

    Names without a `/` are the old niche lists (`Dental list`, `3PL list`).
    Not this tool's business; they pass as ignored.
    """
    rows = [f"{c.id}:{c.name}" for c in campaigns]
    stage.arrive(rows)
    orphans: list[dict] = []
    ignored = 0
    for c, rid in zip(campaigns, rows):
        name = c.name or ""
        if _looks_like_lane(name) and c.id not in tab_ids:
            stage.stop(rid, "orphans:not_in_tab", name)
            orphans.append({"id": c.id, "name": name, "status": c.status})
        else:
            stage.pass_on(rid)
            if not _looks_like_lane(name):
                ignored += 1
    return orphans, ignored


# ──────────────────────────────────────────────────────────── the whole run

@dataclass
class Run:
    """One reconcile, start to finish. One function owns the stage order so
    the CLI and the selftest can never wire it two different ways."""
    ledger: Ledger
    rows: list[TabRow] = field(default_factory=list)
    blanks: int = 0
    actions: list[Action] = field(default_factory=list)
    checks: list[dict] = field(default_factory=list)
    orphans: list[dict] = field(default_factory=list)
    ignored: int = 0
    workspace: list[CheckView] = field(default_factory=list)
    incomplete: list[dict] = field(default_factory=list)
    excluded_rows: list[dict] = field(default_factory=list)   # select_channel's other pile
    seats: tuple[str, ...] = ()                               # heyreach only, for reporting

    @property
    def failed_checks(self) -> list[dict]:
        return [c for c in self.checks if c["reason"]]


def reconcile(provider, grid: list[list[str]], *, apply: bool = False,
             sheet_id: str = SHEET_ID, write_cell=write_id_cell, log=None,
             provider_name: str = "instantly",
             specs: dict | None = None,
             variant_policy: str = "all", content_copy: str = "doc",
             copy_doc_errors: dict[str, str] | None = None,
             heyreach_seat_ids: tuple[str, ...] = ()) -> Run:
    """table -> [copy] -> match -> [apply] -> check -> orphans, in that
    order. `copy` runs for Smartlead (`copy_stage`, `CampaignSpec`) AND
    HeyReach (`linkedin_copy_stage`, `LinkedInSpec`) — two disjoint
    functions sharing one ledger stage name; the Instantly report shape is
    unchanged.

    The channel filter (`select_channel`) runs BETWEEN `tab_rows` and
    `table_stage`, symmetrically for every provider: an instantly/smartlead
    run never sees a `LinkedIn` row, a heyreach run never sees anything
    else. Excluded rows never arrive at any stage; the count lives on
    `Run.excluded_rows`, the rows themselves in the run report's
    `extra["excluded_rows"]`.

    `check` runs last so that a dry run judges CURRENT provider state (what
    an apply would fix) and an apply judges the state it just produced (the
    verdict).
    """
    run = Run(ledger=Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS))
    run.rows, run.blanks = tab_rows(grid, id_index=id_index(provider_name))
    channel_rows, run.excluded_rows = select_channel(run.rows, channel_for(provider_name))
    table_survivors = table_stage(run.ledger.stage("table"), channel_rows,
                                  provider_name=provider_name)

    if provider_name == "smartlead":
        match_input, copy_refused = copy_stage(
            run.ledger.stage("copy"), table_survivors, specs or {},
            variant_policy=variant_policy, content_copy=content_copy,
            copy_doc_errors=copy_doc_errors)
    elif provider_name == "heyreach":
        match_input, copy_refused = linkedin_copy_stage(
            run.ledger.stage("copy"), table_survivors, specs or {},
            copy_doc_errors=copy_doc_errors)
    else:
        match_input, copy_refused = table_survivors, []

    workspace = workspace_views(provider, provider_name)
    by_id = {v.id: v for v in workspace if v.id}
    by_name: dict[str, CheckView] = {}
    for v in workspace:
        by_name.setdefault(v.name or "", v)

    # Fetched ONCE, before `plan()`, `apply_actions()` AND `check_stage()`
    # all need it — `HeyReachProvider.accounts()` caches per instance
    # anyway, but this keeps `plan()` a pure function over an
    # already-fetched snapshot, same law as `by_id`/`by_name` above.
    heyreach_accounts: dict[str, Account] | None = None
    if provider_name == "heyreach":
        heyreach_accounts = provider.accounts()

    plan_actions = plan(match_input, by_id, by_name, provider_name=provider_name,
                        heyreach_accounts=heyreach_accounts)
    match_stage(run.ledger.stage("match"), plan_actions)
    run.actions = plan_actions + copy_refused

    if provider_name == "heyreach":
        run.seats = tuple(sorted(heyreach_accounts or {}))

    live_views: dict[str, CheckView] | None = None
    if apply and provider_name == "heyreach":
        # One `provider.campaign(cid)` per distinct resolved id (≤8 calls;
        # the list endpoint above carries no sequence) — `apply_actions`'
        # rename/adopt/unchanged branches reuse this instead of a second
        # fetch for their "before" read.
        live_views = {}
        for a in plan_actions:
            cid = a.campaign_id
            if not cid or cid in live_views:
                continue
            c = provider.campaign(cid)
            if c is not None:
                live_views[cid] = view_from_heyreach(c)

    if apply:
        apply_actions(provider, [a for a in plan_actions if not a.stop],
                      run.ledger.stage("apply"), sheet_id=sheet_id,
                      write_cell=write_cell, log=log, provider_name=provider_name,
                      specs=specs, variant_policy=variant_policy,
                      incomplete=run.incomplete, live_views=live_views,
                      heyreach_seat_ids=heyreach_seat_ids)
        workspace = workspace_views(provider, provider_name)
        by_id = {v.id: v for v in workspace if v.id}

    if provider_name in ("smartlead", "heyreach"):
        # Per-row fetch only for the ids rows actually resolve to — a
        # Smartlead campaign read is four requests and the cheap list call
        # above carries no sequence/sender detail to judge from; HeyReach's
        # list endpoint is the same shape, for the same reason.
        check_by_id: dict[str, CheckView] = {}
        view_fn = view_from_smartlead if provider_name == "smartlead" else view_from_heyreach
        for a in run.actions:
            cid = a.effective_id
            if not cid or cid in check_by_id:
                continue
            full = provider.campaign(cid)
            if full is not None:
                check_by_id[cid] = view_fn(full)
    else:
        check_by_id = by_id

    run.checks = check_stage(run.ledger.stage("check"), run.actions, check_by_id,
                             provider_name=provider_name, incomplete=run.incomplete,
                             specs=specs, variant_policy=variant_policy,
                             heyreach_accounts=heyreach_accounts)
    tab_ids = {a.effective_id for a in run.actions if a.effective_id}
    run.orphans, run.ignored = orphans_stage(
        run.ledger.stage("orphans"), workspace, tab_ids)
    run.workspace = workspace
    return run


# ───────────────────────────────────────────────────────────────── output

def _short(cid: str | None) -> str:
    return (cid or "")[:8]


def plan_table(actions: list[Action]) -> str:
    """row · name · action · source · reason — the whole decision on one
    screen, in tab order, so the plan can be read before it is applied."""
    header = ("row", "name", "action", "source", "reason")
    lines = [header]
    for a in actions:
        if a.stop:
            source, reason = "", f"{a.stop} {a.detail}".strip()
        elif a.action == "unchanged":
            source, reason = _short(a.campaign_id), "already named right"
        elif a.action == "rename":
            source, reason = _short(a.campaign_id), f"was {a.current_name!r}"
        elif a.action == "adopt":
            source, reason = _short(a.campaign_id), "campaign with this exact name exists"
        elif a.source_id:
            source = f"row{a.source_row} {_short(a.source_id)}"
            reason = a.source_why
        else:
            source, reason = "", "copy doc"
        lines.append((str(a.row.row), a.row.name, a.action, source, reason))
    widths = [max(len(r[i]) for r in lines) for i in range(len(header))]
    out = []
    for i, r in enumerate(lines):
        out.append("  ".join(c.ljust(widths[j]) for j, c in enumerate(r)).rstrip())
        if i == 0:
            out.append("  ".join("-" * w for w in widths))
    return "\n".join(out)


def _print_run(actions: list[Action], checks: list[dict], orphans: list[dict],
               ignored: int) -> None:
    print(plan_table(actions))

    counts: dict[str, int] = {}
    for a in actions:
        counts[a.stop or a.action] = counts.get(a.stop or a.action, 0) + 1
    print("\nplan: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))

    stops = [c for c in checks if c["reason"]]
    print(f"\ncheck: {len(checks) - len(stops)} of {len(checks)} rows pass")
    by_reason: dict[str, list[dict]] = {}
    for c in stops:
        by_reason.setdefault(c["reason"], []).append(c)
    for reason, rows in sorted(by_reason.items()):
        print(f"  {reason}  ({len(rows)})")
        for c in rows:
            print(f"    row{c['row']:<3} {c['name']}  {c['detail']}")

    print(f"\norphans: {len(orphans)} named like a tab row but not in the tab "
          f"({ignored} list campaigns ignored)")
    for o in orphans:
        print(f"  {o['id']}  {o['name']}")


def run_label(label: str, apply: bool) -> str:
    """`campaign-reconcile[-<label>][-apply]`. The tool name always stays in
    the filename — `tools/ingest/runs/` holds every ingest tool's reports, so
    a bare `--label dry-1` would be unreadable a week later."""
    stem = TOOL.replace("_", "-")
    if label and label != stem:
        stem = f"{stem}-{label}"
    return stem + ("-apply" if apply else "")


# ─────────────────────────────────────────────────────────────── selftest

class FakeInstantly:
    """In-memory Instantly for `--selftest`: no key, no network, and every
    call recorded so the test can assert what would have been sent."""

    def __init__(self, campaigns: list[dict], *, fail_post: str | None = None,
                 silent_fields: tuple[str, ...] = ()) -> None:
        self._by_id = {c["id"]: copy.deepcopy(c) for c in campaigns}
        self.calls: list[tuple] = []
        self.fail_post = fail_post          # substring -> POST raises once
        self.silent_fields = silent_fields  # fields a write pretends to apply
        self._next = 0

    def campaigns_raw(self) -> list[dict]:
        return [copy.deepcopy(c) for c in self._by_id.values()]

    def campaign_raw(self, cid: str) -> dict | None:
        c = self._by_id.get(cid)
        return copy.deepcopy(c) if c else None

    def rename_campaign(self, cid: str, name: str) -> dict:
        """Mirrors `InstantlyProvider.rename_campaign`'s shape (PATCH, then
        hand back the read-back campaign) without modelling the pause/re-
        activate recovery — this fixture carries no `status`-flips-on-
        PATCH behaviour and no `/activate` route, so there is nothing for
        that recovery to do here. `test_ingest.py` exercises the real
        recovery path against the real `InstantlyProvider` class directly."""
        self._request("PATCH", f"/campaigns/{cid}", {"name": name})
        return self.campaign_raw(cid)

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        self.calls.append((method, path, copy.deepcopy(body)))
        if method == "PATCH":
            cid = path.rsplit("/", 1)[-1]
            for k, v in (body or {}).items():
                if k not in self.silent_fields:
                    self._by_id[cid][k] = v
            return self._by_id[cid]
        if method == "POST" and path == "/campaigns":
            if self.fail_post and self.fail_post in json.dumps(body or {}):
                raise RuntimeError(f"instantly POST /campaigns -> 400: "
                                   f"unsupported field {self.fail_post}")
            self._next += 1
            new_id = f"new-{self._next}"
            created = {k: copy.deepcopy(v) for k, v in (body or {}).items()
                       if k not in self.silent_fields}
            created["id"] = new_id
            self._by_id[new_id] = created
            return copy.deepcopy(created)
        raise RuntimeError(f"unexpected {method} {path}")


def _fixture_campaign(cid: str, name: str, **over) -> dict:
    """A known-good campaign; `over` breaks exactly one thing at a time."""
    base = {
        "id": cid, "name": name, "status": 0,
        "campaign_schedule": {"schedules": [{"name": "New schedule",
                                             "timing": {"from": "09:00", "to": "18:00"},
                                             "days": {str(d): True for d in range(7)},
                                             "timezone": "America/Detroit"}]},
        "email_gap": 12, "random_wait_max": 5, "text_only": True,
        "email_list": ["eric@allnairon.com"], "daily_limit": 10000,
        "stop_on_reply": True, "stop_on_auto_reply": False,
        "link_tracking": False, "open_tracking": False,
        "insert_unsubscribe_header": True, "bcc_list": [REQUIRED_BCC],
        "match_lead_esp": True,
        "sequences": [{"steps": [{"type": "email", "delay": 0, "delay_unit": "days",
                                  "variants": [{"subject": "Hi {{firstName}}",
                                                "body": "<div>{{firstName}} in {{location}}</div>",
                                                "v_disabled": False}]}]}],
    }
    base.update(over)
    return base


def _fixture_workspace() -> list[dict]:
    three_steps = [{"steps": [
        {"type": "email", "delay": 3, "delay_unit": "days",
         "variants": [{"subject": "A {{firstName}}", "body": "<div>{{outreach_hook}}</div>"}]},
        {"type": "email", "delay": 5, "delay_unit": "days",
         "variants": [{"subject": "B", "body": "<div>{{outreach_hook}}</div>"}]},
        {"type": "email", "delay": 0, "delay_unit": "days",
         "variants": [{"subject": "C", "body": "<div>{{firstName}}</div>"}]},
    ]}]
    pending = [{"steps": [{"type": "email", "delay": 0, "delay_unit": "days",
                           "variants": [{"subject": COPY_PENDING,
                                         "body": PLACEHOLDER_BODY,
                                         "v_disabled": False}]}]}]
    only_first = [{"steps": [{"type": "email", "delay": 0, "delay_unit": "days",
                              "variants": [{"subject": "Hi {{firstName}}",
                                            "body": "<div>no hook here</div>"}]}]}]
    return [
        _fixture_campaign("c-unchanged", "sales/Ops/L3/Head/11-250/owner-reporting"),
        _fixture_campaign("c-rename", "Ops/l3/old/11-250/triage-escalation"),
        _fixture_campaign("c-adopt", "sales/Leasing/L2/Manager/11-250/speed-to-lead"),
        _fixture_campaign("c-podcast", "PM/2026-09/podcast-invite", sequences=three_steps),
        _fixture_campaign("c-copy", "sales/Maintenance/L2/Coordinator/11-250/copy-pending",
                          sequences=pending),
        _fixture_campaign("c-vars", "sales/Maintenance/L2/Coordinator/11-250/vars-missing",
                          sequences=only_first),
        _fixture_campaign("c-unconfigured",
                          "sales/Maintenance/L2/Coordinator/11-250/not-configured",
                          bcc_list=[]),
        _fixture_campaign("c-orphan", "PM/2025-old/lane-thing"),
        _fixture_campaign("c-list", "Dental list"),
    ]


def _views(campaigns: list[dict]) -> tuple[dict[str, CheckView], dict[str, CheckView]]:
    """`(by_id, by_name)` — the CheckView-shaped maps `plan`/`check_stage`/
    `orphans_stage` take, from a list of raw Instantly dicts."""
    vs = [view_from_instantly(c) for c in campaigns]
    return {v.id: v for v in vs}, {v.name: v for v in vs}


# ─────────────────────────────────────────────── Smartlead: fake + fixtures

class FakeSmartlead:
    """In-memory Smartlead for `--selftest`: no key, no network. Builds its
    `Campaign`s via the REAL `smartlead.assemble_campaign` over the JSON
    fixture's `{campaign, sequences, email_accounts}` triples, so a test
    against this fake proves the real normaliser (the BCC intersection, the
    delay inversion on read) rather than a hand-rolled shortcut.

    Deliberately defines NO `activate`, `add_lead` or `assign_accounts` — a
    stray call from this package is an AttributeError, not a silent
    success (guardrail: this package never activates a campaign or pushes a
    lead, under any flag).
    """

    name = "smartlead"
    dry_run = False

    def __init__(self, workspace: dict, *, fail_create: str | None = None,
                 incomplete: str | None = None, rename_unsupported: bool = False,
                 fail_rename: str | None = None) -> None:
        self.api_key = "fake"
        self.pushes_skipped = 0
        self.reactivations = 0
        self.fail_create = fail_create            # a name substring -> create raises
        self.incomplete = incomplete              # a name substring -> SmartleadCreateIncomplete
        self.rename_unsupported = rename_unsupported
        self.fail_rename = fail_rename            # a name substring -> a GENERIC rename error
                                                   # (SmartleadError, not SmartleadRenameUnsupported)
        self.calls: list[tuple] = []
        self._campaigns: dict[str, Campaign] = {}
        self._accounts: dict[str, dict] = {}
        self._next = 0
        for triple in workspace.get("campaigns", []):
            for acct in triple.get("email_accounts", []):
                self._accounts.setdefault(str(acct.get("id")), acct)
            built = smartlead.assemble_campaign(
                triple["campaign"], triple.get("sequences", []),
                triple.get("email_accounts", []))
            self._campaigns[built.id] = built

    def campaign(self, cid) -> Campaign | None:
        self.calls.append(("campaign", str(cid)))
        return self._campaigns.get(str(cid))

    def campaigns(self) -> list[Campaign]:
        """Mirrors the real list endpoint: id/name/status only — empty
        steps/senders by construction, never the rich per-id shape."""
        self.calls.append(("campaigns",))
        return [Campaign(id=c.id, name=c.name, status=c.status, raw=c.raw)
                for c in self._campaigns.values()]

    def create_campaign(self, name: str, config: dict) -> Campaign:
        self.calls.append(("create_campaign", name, copy.deepcopy(config)))
        if self.fail_create and self.fail_create in name:
            raise RuntimeError(f"fake smartlead: create refused for {name!r}")
        self._next += 1
        new_id = f"fake-{self._next}"
        if self.incomplete and self.incomplete in name:
            # The campaign DOES exist, half-built — exactly what
            # `apply:incomplete_build` protects against being silently
            # adopted as done on a later run.
            self._campaigns[new_id] = Campaign(id=new_id, name=name, status="draft")
            raise SmartleadCreateIncomplete(new_id, ["sequence delays did not round-trip"])
        steps = tuple(config.get("steps") or ())
        settings = config.get("settings") or {}
        # A fresh create assigns NO senders (WP13's job) — check:not_configured
        # is the correct, expected outcome right after this package's own
        # apply, not a bug in this fake.
        campaign = Campaign(id=new_id, name=name, status="draft", steps=steps,
                            senders=(), bcc=(),
                            text_only=bool(settings.get("send_as_plain_text")),
                            raw={"config": config})
        self._campaigns[new_id] = campaign
        return campaign

    def update_campaign(self, cid, patch: dict) -> dict:
        """Applies a schedule/settings patch onto the fake campaign's `raw`
        dict (where `apply_actions`'s adopt path reads settings back from —
        `live.raw.get(field_name)`, exactly like a real read-back) and
        returns the same `{"id", "applied", "unverified"}` shape the real
        `SmartleadProvider.update_campaign` does. Always verifies clean —
        this fake has no mechanism for a write silently not landing; that
        failure mode is `smartlead.py`'s own test suite's job, not this
        reconciler's."""
        self.calls.append(("update_campaign", str(cid), copy.deepcopy(patch)))
        campaign = self._campaigns.get(str(cid))
        if campaign is None:
            raise smartlead.SmartleadError(f"fake smartlead: no such campaign {cid}")
        raw = dict(campaign.raw or {})
        raw.update(patch)
        updated = dataclasses.replace(campaign, raw=raw)
        if "send_as_plain_text" in patch:
            updated = dataclasses.replace(updated, text_only=bool(patch["send_as_plain_text"]))
        self._campaigns[str(cid)] = updated
        return {"id": str(cid), "applied": dict(patch), "unverified": []}

    def set_sequence(self, cid, steps: list[Step]) -> None:
        self.calls.append(("set_sequence", str(cid), copy.deepcopy(steps)))
        campaign = self._campaigns.get(str(cid))
        if campaign is None:
            raise smartlead.SmartleadError(f"fake smartlead: no such campaign {cid}")
        self._campaigns[str(cid)] = dataclasses.replace(campaign, steps=tuple(steps))

    def rename_campaign(self, cid, name: str) -> dict:
        self.calls.append(("rename_campaign", str(cid), name))
        if self.fail_rename and self.fail_rename in name:
            # A 5xx / exhausted retry / timeout — anything that is NOT the
            # documented "no rename endpoint" case. Regression lock for the
            # WP12 review fix: this must stop the row `apply:api_error`,
            # never escape `apply_actions` (2026-09-15).
            raise smartlead.SmartleadError("fake: 500 internal error")
        if self.rename_unsupported:
            raise SmartleadRenameUnsupported("fake: no rename endpoint")
        old = self._campaigns.get(str(cid))
        if old is not None:
            self._campaigns[str(cid)] = dataclasses.replace(old, name=name)
        return {"id": str(cid), "name": name}


def _sl_views(campaigns: list[Campaign]) -> tuple[dict[str, CheckView], dict[str, CheckView]]:
    vs = [view_from_smartlead(c) for c in campaigns]
    return {v.id: v for v in vs}, {v.name: v for v in vs}


# ────────────────────────────────────────────── HeyReach: fake + fixtures

# A tiny, LOCAL vendor-status vocabulary — NOT `heyreach.HEYREACH_STATUS`.
# This fake deliberately never imports `heyreach.py` at all (the selftest
# must never depend on WPL1 being importable); it proves THIS package's own
# logic (`_expected_heyreach_steps`, `_sequence_mismatch`, `canonical_
# tokens`, `apply_actions`, `judge_check`) against plain `provider.Campaign`/
# `Step`/`Variant` objects, the shared vocabulary both sides speak — WPL1's
# own test suite is where its tree-building internals get proven.
_FAKE_HEYREACH_STATUS: dict[str, str] = {
    "DRAFT": "draft", "IN_PROGRESS": "active", "STARTING": "active",
    "FAILED": "unhealthy", "FINISHED": "completed",
}


def _to_single_brace(text: str) -> str:
    """The inverse of `canonical_tokens`, LOCAL to this fake: `{{first_name}}`
    -> `{first_name}`, only for names in `copy_doc.LINKEDIN_KNOWN_TOKENS`.
    Used by `FakeHeyReach(single_brace=True)` to simulate WPL1's own
    single-brace storage, so `check:token_syntax_normalised` is exercised
    against a real round trip through `canonical_tokens` rather than a
    body the test hand-wrote already single-braced."""
    def _sub(m: re.Match) -> str:
        name = m.group(1)
        return "{" + name + "}" if name in copy_doc.LINKEDIN_KNOWN_TOKENS else m.group(0)
    return VAR_RE.sub(_sub, text)


def _fake_heyreach_steps(messages: list[dict], *, single_brace: bool) -> tuple[Step, ...]:
    """`[{"kind": "request"|"message", "body": ..., "delay_after_days": N}, ...]`
    (request first) -> `Step`s. `variants[0].subject` is left `""` on
    purpose — matching WPL1's real `steps_from_sequence`, which never sets
    it either (position alone is the kind, on both sides), so a test
    against this fake proves `_sequence_mismatch`'s tolerance of that shape
    rather than a shape the real provider never actually produces."""
    steps = []
    for m in messages:
        body = _to_single_brace(m["body"]) if single_brace else m["body"]
        steps.append(Step(delay_after_days=m.get("delay_after_days", 0),
                          variants=(Variant(body=body),)))
    return tuple(steps)


class FakeHeyReach:
    """In-memory HeyReach for `--selftest`: no key, no network, every call
    recorded in `self.calls`. Built from `fixtures/wpl3-heyreach-workspace.json`
    (a flat `{"campaigns": [{"id", "name", "status", "senders", "messages"},
    ...]}` shape — no HeyReach tree at all, since this fake speaks only the
    shared `provider.Step`/`Variant` vocabulary, never WPL1's internals).

    Deliberately defines ONLY `campaign`, `campaigns`, `create_campaign`,
    `rename_campaign`, `set_sequence`, `accounts`, `assign_accounts` — no
    `activate`, `add_lead` or `update_campaign`, so a stray call from this
    package is an `AttributeError`, never a silent success (guardrail: no
    lead push, no activation, no status write on this path, ever).

    Constructor knobs: `fail_create` (a name substring -> `create_campaign`
    raises), `incomplete` (a name substring -> that campaign's READ always
    comes back one step short of whatever was actually stored, simulating
    "create succeeds, the read-back sequence comes back short" without
    needing a special exception type this package would have to import
    from WPL1 to catch), `seats` (default two, `()` to exercise
    `apply:no_seats`), `running` (a name substring whose status is
    IN_PROGRESS), `single_brace` (stores every loaded body single-braced,
    to exercise `check:token_syntax_normalised`).

    `accounts()` gives each default seat a real `firstName`/`lastName`/
    `id`/`authIsValid` (`_SEAT_DIRECTORY` below) — the WPL3 "Refinement"
    (decisions.md, 2026-09-17) dedicated-seat rule resolves column N
    against exactly this shape, so a fake that left `raw` empty could
    never exercise it. Any seat email not in the directory (a caller
    testing a THIRD, unrelated seat) still gets a usable first name,
    derived from its local part."""

    name = "heyreach"
    dry_run = False
    _SEAT_DIRECTORY: dict[str, tuple[str, str, int]] = {
        "luka@fake.li": ("Luka", "Eric", 1001),
        "mahan@fake.li": ("Mahan", "Khan", 1002),
    }

    def __init__(self, workspace: dict, *, seats: tuple[str, ...] | None = None,
                 fail_create: str | None = None, incomplete: str | None = None,
                 running: str | None = None, single_brace: bool = False) -> None:
        self.api_key = "fake"
        self.pushes_skipped = 0
        self.reactivations = 0
        self.fail_create = fail_create
        self.incomplete = incomplete
        self.calls: list[tuple] = []
        self._campaigns: dict[str, Campaign] = {}
        self._next = 0
        self._seats: tuple[str, ...] = (
            ("luka@fake.li", "mahan@fake.li") if seats is None else tuple(seats))
        for entry in workspace.get("campaigns", []):
            steps = _fake_heyreach_steps(entry.get("messages") or [], single_brace=single_brace)
            vendor_status = entry.get("status", "DRAFT")
            if running and running in entry["name"]:
                vendor_status = "IN_PROGRESS"
            self._campaigns[str(entry["id"])] = Campaign(
                id=str(entry["id"]), name=entry["name"],
                status=_FAKE_HEYREACH_STATUS.get(vendor_status, "unknown"),
                steps=steps, senders=tuple(entry.get("senders") or ()),
                raw={"status": vendor_status},
            )

    def campaign(self, cid) -> Campaign | None:
        self.calls.append(("campaign", str(cid)))
        c = self._campaigns.get(str(cid))
        if c is None:
            return None
        if self.incomplete and self.incomplete in (c.name or "") and c.steps:
            # "create succeeds, the read-back sequence comes back short" —
            # a permanently truncated READ, regardless of what a later
            # `set_sequence` call stores, so the post-write verification
            # this package always does is what has to catch it, not the
            # write call's own return value.
            return dataclasses.replace(c, steps=c.steps[:-1])
        return c

    def campaigns(self) -> list[Campaign]:
        """Mirrors the real list endpoint: id/name/status/senders — EMPTY
        steps, never the rich per-id shape."""
        self.calls.append(("campaigns",))
        return [Campaign(id=c.id, name=c.name, status=c.status, senders=c.senders,
                         raw=c.raw) for c in self._campaigns.values()]

    def create_campaign(self, name: str, config: dict) -> Campaign:
        self.calls.append(("create_campaign", name, copy.deepcopy(config)))
        if self.fail_create and self.fail_create in name:
            raise RuntimeError(f"fake heyreach: create refused for {name!r}")
        if not config.get("account_ids"):
            # Mirrors the live contract (heyreach.py's `create_campaign`
            # docstring; `LinkedInAccountIds` confirmed required 2026-09-17,
            # `tools/ingest/runs/2026-09-17-wpl1-smoke-write.json`) — a fake
            # that accepted an empty `account_ids` here is exactly how the
            # missing-field bug shipped past 347 selftest checks the first
            # time (WPL3 review, 2026-09-17).
            raise RuntimeError(
                "fake heyreach: create_campaign called with no account_ids "
                "(live API 400s: 'The LinkedInAccountIds field is required.')")
        self._next += 1
        new_id = f"fake-hr-{self._next}"
        steps = tuple(config.get("steps") or ())
        self._campaigns[new_id] = Campaign(id=new_id, name=name, status="draft",
                                           steps=steps, senders=(), raw={"status": "DRAFT"})
        return self.campaign(new_id)

    def rename_campaign(self, cid, name: str) -> dict:
        self.calls.append(("rename_campaign", str(cid), name))
        c = self._campaigns.get(str(cid))
        if c is not None:
            self._campaigns[str(cid)] = dataclasses.replace(c, name=name)
        return {"id": str(cid), "name": name}

    def set_sequence(self, cid, steps) -> None:
        self.calls.append(("set_sequence", str(cid), list(steps)))
        c = self._campaigns.get(str(cid))
        if c is None:
            raise RuntimeError(f"fake heyreach: no such campaign {cid}")
        self._campaigns[str(cid)] = dataclasses.replace(c, steps=tuple(steps))

    def accounts(self) -> dict[str, Account]:
        self.calls.append(("accounts",))
        out: dict[str, Account] = {}
        for s in self._seats:
            first, last, seat_id = self._SEAT_DIRECTORY.get(
                s, (s.split("@", 1)[0].capitalize(), "", abs(hash(s)) % 100000))
            out[s] = Account(email=s, from_name=(f"{first} {last}".strip() or None),
                             healthy=True,
                             raw={"id": seat_id, "firstName": first, "lastName": last,
                                  "authIsValid": True})
        return out

    def assign_accounts(self, cid, emails: list[str]) -> None:
        self.calls.append(("assign_accounts", str(cid), list(emails)))
        c = self._campaigns.get(str(cid))
        if c is None:
            raise RuntimeError(f"fake heyreach: no such campaign {cid}")
        self._campaigns[str(cid)] = dataclasses.replace(c, senders=tuple(emails))


def _hr_views(campaigns: list[Campaign]) -> tuple[dict[str, CheckView], dict[str, CheckView]]:
    vs = [view_from_heyreach(c) for c in campaigns]
    return {v.id: v for v in vs}, {v.name: v for v in vs}


def _linkedin_copy_section(name: str, *, note: str | None = None,
                          messages: list[str] | None = None,
                          delay_labels: list[str | None] | None = None,
                          approved: str | None = "yes") -> str:
    """Builds one `## ` section of LinkedIn-sequence-doc markdown, in
    exactly the shape `copy_doc.parse_linkedin_text` expects — mirrors
    `_copy_doc_section`'s role for the Smartlead doc, so the selftest
    exercises the REAL parser rather than hand-built `LinkedInSpec`
    objects. `note=None` (or `""`) writes the doc's own blank-request
    placeholder; a non-empty string writes it as the connection note.
    `messages` is the Message N bodies in order (at least one, matching
    the real doc's own requirement); `delay_labels[i]` optionally adds a
    literal `(+K days)` to that message's heading. `approved=None` omits
    the `Approve:` line entirely (exercises `copy:approval_unmarked`)."""
    messages = messages or ["Message 1 body.\n\n- {{sender_first_name}}"]
    lines = [f"## {name}", "", "**Request**", "```",
            note if note else "(blank — no note, plain connection request)",
            "```", ""]
    for i, body in enumerate(messages, start=1):
        label = f"**Message {i}**"
        if delay_labels and i - 1 < len(delay_labels) and delay_labels[i - 1] is not None:
            label = f"**Message {i} (+{delay_labels[i - 1]} days)**"
        lines += [label, "```", body, "```", ""]
    if approved is not None:
        lines += [f"Approve: {approved}", ""]
    return "\n".join(lines)


def _wpl3_copy_doc_text() -> str:
    """The whole synthetic LinkedIn copy doc for the heyreach selftest —
    one section per `li/...` row in `wpl3-campaigns-tab-linkedin.csv` that
    actually needs one, every one `Approve: yes` so the approval gate never
    blocks the apply scenarios below (the gate itself is tested separately,
    directly, not through this doc) — EXCEPT two rows this doc deliberately
    diverges from the tab on:

    - `li/sales/L2/Manager/no-note` (row 16) has NO section at all — this
      IS the fixture for `copy:no_section`, so adding one here would erase
      the scenario it exists to prove.
    - `li/sales/L2/Manager/note` (row 17) has a section, but carries
      `Approve: changes` instead of `yes` — the fixture for
      `copy:not_approved`.
    """
    podcast_msgs = ["{{first_name}}, {{outreach_hook}} want to connect?\n\n- {{sender_first_name}}",
                   "Following up on that.\n\n- {{sender_first_name}}",
                   "Last note from me.\n\n- {{sender_first_name}}"]
    mentorship_msgs = ["{{first_name}}, {{outreach_hook}} open to a quick call?\n\n- {{sender_first_name}}",
                       "Second message body.\n\n- {{sender_first_name}}",
                       "Third message body.\n\n- {{sender_first_name}}"]
    sales_msgs = ["{{first_name}}, worth a look at {{company_name}}?\n\n- {{sender_first_name}}",
                 "Circling back on this.\n\n- {{sender_first_name}}",
                 "Last one from me.\n\n- {{sender_first_name}}"]
    content_msgs = ["{{first_name}}, curious what eats the day at {{company_name}}?\n\n- {{sender_first_name}}",
                   "Still curious on this one.\n\n- {{sender_first_name}}",
                   "Last note here.\n\n- {{sender_first_name}}"]
    parts = [
        _linkedin_copy_section("li/podcast/L4/Owner/no-note", messages=podcast_msgs),
        _linkedin_copy_section("li/podcast/L4/Owner/note",
                              note="{{first_name}}, would love to connect.",
                              messages=podcast_msgs),
        _linkedin_copy_section("li/mentorship/L4/Owner/no-note", messages=mentorship_msgs),
        _linkedin_copy_section("li/mentorship/L4/Owner/note",
                              note="{{first_name}}, would love to connect.",
                              messages=mentorship_msgs),
        _linkedin_copy_section("li/sales/L3/Ops/no-note", messages=sales_msgs),
        _linkedin_copy_section("li/sales/L3/Ops/note",
                              note="{{first_name}}, would love to connect.",
                              messages=sales_msgs),
        _linkedin_copy_section("li/content/L2/Manager/no-note", messages=content_msgs),
        _linkedin_copy_section("li/content/L2/Manager/note",
                              note="{{first_name}}, would love to connect.",
                              messages=content_msgs),
        # Row 17: a real section, deliberately unapproved -> copy:not_approved.
        # Row 16 (`li/sales/L2/Manager/no-note`) is intentionally absent —
        # see the docstring above.
        _linkedin_copy_section("li/sales/L2/Manager/note",
                              note="{{first_name}}, would love to connect.",
                              messages=sales_msgs, approved="changes"),
    ]
    return "\n".join(parts)


def _copy_doc_section(name: str, *, tab_row: int, vars_: str, steps: list[list[tuple[str, str]]],
                      delays: list[int] | None = None) -> str:
    """Builds one `### ` section of copy-doc markdown, in exactly the shape
    `copy_doc.parse_text` expects, so the selftest exercises the REAL parser
    rather than hand-built `CampaignSpec` objects. `steps` is a list of
    steps, each a list of `(subject, body)` variant tuples."""
    delays = delays if delays is not None else [0] * len(steps)
    lines = [
        f"### {name}", "",
        "Instantly id: `none`",
        f"Tab row {tab_row}", "",
        "| field | value |",
        "|---|---|",
        "| status | Draft (0) |",
        "| senders | 5 |",
        "| bcc_list | crm@naironai.com |",
        "| text_only | true |",
        "| daily_limit | 100 |",
        "| email_gap | 12 |",
        f"| delays per step | [{', '.join(str(d) for d in delays)}] |",
        "| schedule window / timezone | 09:00–18:00 / America/Detroit |",
        f"| required vars (tab) | {vars_} |",
        "",
    ]
    for i, variants in enumerate(steps, start=1):
        lines.append(f"**Step {i}** (delay {delays[i - 1]}d)")
        lines.append("")
        for j, (subject, body) in enumerate(variants, start=1):
            lines.append(f"_Variant {j}_")
            lines.append("```")
            lines.append(f"Subject: {subject}")
            lines.append("")
            lines.append(body)
            lines.append("```")
            lines.append("")
    return "\n".join(lines) + "\n"


def _wp12_copy_doc_text() -> str:
    """The whole synthetic copy doc for the smartlead selftest — one section
    per row in `wp12-campaigns-tab-smartlead.csv` that needs one (row 7,
    `no-section-sl`, deliberately has none, to exercise `copy:no_section`)."""
    parts = [
        _copy_doc_section(
            "sales/Ops/L3/Head/11-250/owner-reporting-sl", tab_row=2,
            vars_="firstName, location",
            steps=[[("Quick one for {{firstName}}",
                    "Hi {{firstName}}, thinking about {{location}}.")]]),
        _copy_doc_section(
            "sales/Ops/L3/Head/11-250/triage-escalation-sl", tab_row=3,
            vars_="firstName",
            steps=[[("Hi {{firstName}}", "Body for {{firstName}}")]]),
        _copy_doc_section(
            "sales/Leasing/L2/Manager/11-250/speed-to-lead-sl", tab_row=4,
            vars_="firstName",
            steps=[[("Hi {{firstName}}", "Body for {{firstName}}")]]),
        _copy_doc_section(
            "sales/Ops/L2/Manager/11-250/new-clean-sl", tab_row=5,
            vars_="firstName, location",
            steps=[[("Hi {{firstName}}", "About {{location}} for {{firstName}}")]]),
        _copy_doc_section(
            "content/Ops/L2/Manager/11-250/content-sl", tab_row=6,
            vars_="firstName",
            steps=[[("COPY PENDING", "COPY PENDING for {{firstName}}")]]),
        # row 7, no-section-sl: deliberately no section at all.
        # 3-2-2 variants per step — the real shape of all 8 podcast/mentorship
        # sections in the live doc (WP12 gate verdict, 2026-09-15), not the
        # 3-3-3 this fixture used before variant_policy=all became the
        # default.
        _copy_doc_section(
            "podcast/L4/Owner/11-250/podcast-sl", tab_row=8,
            vars_="firstName, outreach_hook",
            delays=[3, 5, 0],
            steps=[
                [("A {{firstName}}", "{{outreach_hook}}"),
                 ("A2 {{firstName}}", "{{outreach_hook}} v2"),
                 ("A3 {{firstName}}", "{{outreach_hook}} v3")],
                [("B", "{{outreach_hook}}"),
                 ("B2", "{{outreach_hook}} v2")],
                [("C", "{{firstName}}"),
                 ("C2", "{{firstName}} v2")],
            ]),
        _copy_doc_section(
            "sales/Leasing/L2/Manager/11-250/owner-report-sl", tab_row=9,
            vars_="firstName",
            steps=[[("Hi {{firstName}}", "a PM company in {{personalization}}")]]),
        _copy_doc_section(
            "sales/Maintenance/L2/Coordinator/11-250/unmapped-sl", tab_row=10,
            vars_="firstName",
            steps=[[("Hi {{firstName}}", "weird token {{someUnknownThing}}")]]),
        _copy_doc_section(
            "sales/Maintenance/L3/Head/11-250/ghost-sl", tab_row=11,
            vars_="firstName",
            steps=[[("Hi {{firstName}}", "Body for {{firstName}}")]]),
        # row 12: the doc's copy for this row now regressed (an unmapped
        # variable), so `copy_stage` refuses it — but column K still holds
        # `sl-stale-refused` from a run when the copy was clean, and that
        # campaign is fully built in the fake workspace. Proves `check`
        # respects the refusal instead of reporting the stale, otherwise-
        # fine live campaign as a pass (WP12 review finding, 2026-09-15).
        _copy_doc_section(
            "sales/Maintenance/L3/Head/11-250/stale-refused-sl", tab_row=12,
            vars_="firstName",
            steps=[[("Hi {{firstName}}", "weird token {{someOtherUnknownThing}}")]]),
    ]
    return "\n".join(parts)


def selftest() -> bool:
    """Fixtures only, no network, no sheet: one row per closed stop reason,
    run through every judge and every stage — Instantly first (the
    regression lock), then Smartlead."""
    ok = True

    def check(name, actual, expected) -> None:
        nonlocal ok
        if actual != expected:
            ok = False
            print(f"FAIL {name}: {actual!r} != {expected!r}", file=sys.stderr)
        else:
            print(f"ok   {name}")

    print("name grammar")
    good, why = parse_name("sales/Ops/L3/Head/11-250/owner-reporting")
    check("6 tokens parse", (good, why),
          (Name("sales", "Ops", "L3", "Head", "11-250", "owner-reporting"), ""))
    check("5 tokens: no function",
          parse_name("podcast/L4/Owner/11-250/podcast")[0],
          Name("podcast", None, "L4", "Owner", "11-250", "podcast"))
    check("content is an approach",
          parse_name("content/Maintenance/L2/Coordinator/11-250/content")[0].approach,
          "content")
    for bad in ("sales/Ops/L3/Head/11-250", "sales/Ops/L3/Head/11-250/a/b/c",
                "outbound/Ops/L3/Head/11-250/x", "sales/Sales/L3/Head/11-250/x",
                "sales/Ops/LX/Head/11-250/x", "sales/Ops/L3/Head Honcho/11-250/x",
                "sales/Ops/L3/Head/11 to 250/x", "sales/Ops/L3/Head//x", ""):
        check(f"bad name rejected: {bad!r}", parse_name(bad)[0], None)

    print("\nid column")
    check("instantly column", id_column("instantly"), "B")
    check("smartlead column", id_column("smartlead"), "K")
    check("heyreach column", id_column("heyreach"), "M")
    check("instantly index", id_index("instantly"), COL_ID)
    check("smartlead index", id_index("smartlead"), COL_SMARTLEAD_ID)
    check("heyreach index", id_index("heyreach"), COL_HEYREACH_ID)
    try:
        id_column("carrier-pigeon")
        check("unknown provider raises", "no exception", "ValueError")
    except ValueError:
        check("unknown provider raises", True, True)
    check("M1 header guard: blank is safe", refuse_unknown_m1(""), None)
    check("M1 header guard: already ours is safe",
          refuse_unknown_m1(HEYREACH_ID_HEADER), None)
    check("M1 header guard: refuses an unknown header",
          refuse_unknown_m1("some other column") is not None, True)
    check("K1 header guard: blank is safe", refuse_unknown_k1(""), None)
    check("K1 header guard: already ours is safe",
          refuse_unknown_k1(SMARTLEAD_ID_HEADER), None)
    check("K1 header guard: refuses an unknown header",
          refuse_unknown_k1("some other column") is not None, True)

    print("\ntab parsing")
    fixture = Path(__file__).resolve().parent / "fixtures" / "campaigns_tab.csv"
    rows, blanks = tab_rows(read_fixture(fixture))
    check("blank separator rows are not rows", blanks, 1)
    check("row numbers are sheet row numbers (header is row 1)",
          [r.row for r in rows][:3], [2, 3, 4])
    check("short rows are normal rows",
          tab_rows([["name", "Instantly id"], ["podcast/L4/Owner/11-250/podcast", "x"]])[0][0].required_vars,
          ())
    check("required vars split, '-' means none",
          (_split_vars("firstName, outreach_hook"), _split_vars("-"), _split_vars("")),
          (("firstName", "outreach_hook"), (), ()))
    check("tab_campaign_ids: first row wins a shared id",
          tab_campaign_ids(rows)["c-podcast"], "podcast/L4/Owner/11-250/podcast")
    check("instantly_id is captured even when it's also the routing column",
          rows[0].instantly_id, rows[0].campaign_id)

    sl_fixture = Path(__file__).resolve().parent / "fixtures" / "wp12-campaigns-tab-smartlead.csv"
    sl_rows, sl_blanks = tab_rows(read_fixture(sl_fixture), id_index=COL_SMARTLEAD_ID)
    check("smartlead tab: 11 rows, no blanks", (len(sl_rows), sl_blanks), (11, 0))
    check("smartlead tab: campaign_id reads column K",
          sl_rows[0].campaign_id, "sl-unchanged")
    check("smartlead tab: instantly_id still reads column B (blank here)",
          sl_rows[0].instantly_id, "")

    print("\nstage: table")
    ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    table = ledger.stage("table")
    survivors = table_stage(table, rows)
    stops = {s.id: s.reason for s in table._stopped}
    check("bad_name stopped", stops.get("row13:sales/Ops/LX/Head/11-250/oops"),
          "table:bad_name")
    check("duplicate_name stopped",
          stops.get("row12:sales/Ops/L3/Head/11-250/owner-reporting"),
          "table:duplicate_name")
    check("table balances", table.to_dict()["arrived"],
          table.to_dict()["passed"] + len(table._stopped))
    check("survivors", len(survivors), len(rows) - 2)

    print("\nstage: match (instantly)")
    workspace = _fixture_workspace()
    by_id, by_name = _views(workspace)
    actions = plan(survivors, by_id, by_name)
    got = {a.row.row: (a.action, a.stop, a.source_row, a.source_why) for a in actions}
    check("unchanged: id present, found, name already right", got[2][:2], ("unchanged", None))
    check("rename: id present, name differs", got[3][:2], ("rename", None))
    check("adopt: no id, a campaign with the exact name exists", got[4][:2], ("adopt", None))
    check("create sales from the same use-case",
          (got[5][0], got[5][2], got[5][3]), ("create", 2, "same use-case (owner-reporting)"))
    check("create sales falls back to the same function",
          (got[6][0], got[6][2], got[6][3]), ("create", 4, "same function (Leasing)"))
    check("podcast row 7 keeps the shared id", got[7][:2], ("rename", None))
    check("podcast row 8 is a clone of it",
          (got[8][0], got[8][2]), ("create", 7))
    # The 2026-09-15 duplicate: a shared-id row whose clone already exists
    # (its id never reached the sheet) must adopt that clone, not make another.
    row8 = next(r for r in survivors if r.row == 8)
    stray = _fixture_campaign("c-stray-clone", row8.name)
    by_name_with_clone = dict(by_name, **{row8.name: view_from_instantly(stray)})
    by_id_with_clone = dict(by_id, **{"c-stray-clone": view_from_instantly(stray)})
    again = {a.row.row: a for a in plan(survivors, by_id_with_clone, by_name_with_clone)}
    check("shared-id row adopts an existing exact-name clone instead of creating",
          (again[8].action, again[8].campaign_id), ("adopt", "c-stray-clone"))
    check("the first row still keeps the shared id", again[7].action, "rename")
    check("content clones a sales campaign of the same function",
          (got[9][0], got[9][2], got[9][3]),
          ("create", 2, "sales settings, same function (Ops)"))
    check("id_not_found", got[10][:2], ("stopped", "match:id_not_found"))
    check("no_source", got[11][:2], ("stopped", "match:no_source"))
    match = ledger.stage("match")
    match_stage(match, actions)
    check("match balances", match.to_dict()["arrived"],
          match.to_dict()["passed"] + len(match._stopped))

    def _row(n: int, name: str, cid: str = "", vars_: tuple = ()) -> TabRow:
        return TabRow(n, name, cid, vars_, "", parse_name(name)[0])

    claimed_twice = plan(
        [_row(2, "sales/Ops/L3/Head/11-250/owner-reporting", "c-unchanged"),
         _row(3, "sales/Ops/L3/Head/11-250/owner-reporting")],
        by_id, by_name)
    check("a campaign already claimed by an earlier row is never adopted twice",
          [a.action for a in claimed_twice], ["unchanged", "create"])
    declared_later = plan(
        [_row(2, "sales/Ops/L3/Head/11-250/owner-reporting"),
         _row(3, "sales/Ops/L3/Head/11-250/triage-escalation", "c-unchanged")],
        by_id, by_name)
    check("a column-id beats a name match, whatever the tab order: row 2 "
          "does not adopt the campaign row 3 declares",
          [(a.action, a.campaign_id) for a in declared_later],
          [("create", None), ("rename", "c-unchanged")])
    check("plan(provider_name=smartlead) never runs the clone-source pass: "
          "a nameless create just has no source, never match:no_source",
          [a.action for a in plan([_row(2, "sales/Ops/L2/Manager/11-250/brand-new")],
                                  {}, {}, provider_name="smartlead")],
          ["create"])

    print("\nstage: check (dry — current provider state)")
    checks = ledger.stage("check")
    results = check_stage(checks, actions, by_id)
    by_row = {c["row"]: c["reason"] for c in results}
    check("unchanged + configured row passes", by_row[2], "")
    check("name_mismatch", by_row[3], "check:name_mismatch")
    check("missing_id (adopt not applied yet)", by_row[4], "check:missing_id")
    check("missing_id (create)", by_row[5], "check:missing_id")
    check("shared_id", by_row[8], "check:shared_id")
    check("missing_id (id names no campaign)", by_row[10], "check:missing_id")
    check("copy_pending", by_row[15], "check:copy_pending")
    check("vars_missing", by_row[16], "check:vars_missing")
    check("not_configured", by_row[17], "check:not_configured")
    check("every surviving row got a verdict", len(results), len(survivors))
    check("check balances", checks.to_dict()["arrived"],
          checks.to_dict()["passed"] + len(checks._stopped))

    row = TabRow(2, "sales/Ops/L3/Head/11-250/owner-reporting", "c1", ("firstName",), "")
    check("not_configured: text_only false",
          judge_check(row, "c1", view_from_instantly(
              _fixture_campaign("c1", row.name, text_only=False)), None),
          ("check:not_configured", "text_only"))
    check("not_configured: empty email_list",
          judge_check(row, "c1", view_from_instantly(
              _fixture_campaign("c1", row.name, email_list=[])), None),
          ("check:not_configured", "email_list"))
    check("not_configured: bcc missing",
          judge_check(row, "c1", view_from_instantly(
              _fixture_campaign("c1", row.name, bcc_list=["x@y.com"])), None),
          ("check:not_configured", "bcc_list"))
    check("incomplete_build: a campaign exists with zero steps",
          judge_check(row, "c1", view_from_instantly(
              _fixture_campaign("c1", row.name, sequences=[])), None)[0],
          "check:incomplete_build")

    print("\nstage: orphans")
    orphan_stage = ledger.stage("orphans")
    workspace_views_i = [view_from_instantly(c) for c in workspace]
    orphans, ignored = orphans_stage(orphan_stage, workspace_views_i, set(tab_campaign_ids(rows)))
    check("orphan: slash-named, not in the tab",
          [o["id"] for o in orphans], ["c-adopt", "c-orphan"])
    check("a list campaign without a slash is ignored, not an orphan", ignored, 1)
    check("orphans balance", orphan_stage.to_dict()["arrived"],
          orphan_stage.to_dict()["passed"] + len(orphan_stage._stopped))
    check("the whole ledger balances", ledger.balanced(), True)

    print("\ncreate bodies (instantly)")
    source = by_id["c-podcast"].raw
    body = build_create_body("podcast/Ops/L3/Head/11-250/podcast", source, placeholder=False)
    check("clone carries the tab name", body["name"], "podcast/Ops/L3/Head/11-250/podcast")
    check("clone copies every sending field",
          [f for f in CLONED_FIELDS if f not in body], [])
    check("clone never carries status or id", set(body) & {"status", "id"}, set())
    check("verify_created: an omitted false flag is not a mismatch",
          _verify_created({"link_tracking": False, "text_only": True},
                          {"text_only": True}), [])
    check("verify_created: a true flag that came back missing IS a mismatch",
          _verify_created({"text_only": True}, {}), ["text_only"])
    check("verify_created: decorated sequences compare canonically",
          _verify_created({"sequences": [{"steps": [{"delay": 0, "variants": [{"subject": "s", "body": "b", "v_disabled": False}]}]}]},
                          {"sequences": [{"steps": [{"delay": 0, "delay_unit": "days", "variants": [{"subject": "s", "body": "b"}]}]}]}), [])
    check("verify_created: a changed body IS a mismatch",
          _verify_created({"sequences": [{"steps": [{"delay": 0, "variants": [{"subject": "s", "body": "b"}]}]}]},
                          {"sequences": [{"steps": [{"delay": 0, "variants": [{"subject": "s", "body": "x"}]}]}]}), ["sequences"])
    check("clone normalizes delays to [3, 5, 0]",
          [s["delay"] for s in body["sequences"][0]["steps"]], target_delays(3))
    content = build_create_body("content/Ops/L2/Manager/11-250/content",
                                by_id["c-unchanged"].raw, placeholder=True)
    check("content body is one placeholder step",
          [(v["subject"], v["body"]) for v in content["sequences"][0]["steps"][0]["variants"]],
          [(COPY_PENDING, PLACEHOLDER_BODY)])
    check("content body carries no sales copy",
          "owner" in json.dumps(content["sequences"]).lower(), False)
    check("content body keeps the source's settings",
          content["bcc_list"], [REQUIRED_BCC])
    check("a rejected field is identified from the error body",
          _rejected_fields("instantly POST /campaigns -> 400: match_lead_esp unsupported"),
          ["match_lead_esp"])

    print("\nstage: apply (fake instantly client, fake sheet)")
    fake = FakeInstantly(_fixture_workspace())
    written: list[tuple] = []
    apply_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    apply_stage = apply_ledger.stage("apply")
    fake_by_id, fake_by_name = _views(fake.campaigns_raw())
    live_actions = [a for a in plan(survivors, fake_by_id, fake_by_name) if not a.stop]
    apply_actions(fake, live_actions, apply_stage, sheet_id="fake",
                  write_cell=lambda s, r, v, column=ID_COLUMN: written.append((r, v, column)))
    check("apply balances", apply_stage.to_dict()["arrived"],
          apply_stage.to_dict()["passed"] + len(apply_stage._stopped))
    check("apply stopped nothing", [s.reason for s in apply_stage._stopped], [])
    check("unchanged rows never arrive at apply",
          apply_stage.to_dict()["arrived"],
          len([a for a in live_actions if a.action != "unchanged"]))
    patches = [c for c in fake.calls if c[0] == "PATCH"]
    check("every rename patches name and nothing else",
          {tuple(c[2]) for c in patches}, {("name",)})
    check("no write ever carries a status key",
          [c for c in fake.calls if "status" in (c[2] or {})], [])
    check("ids are written back into column B (the instantly default)",
          [(r, col) for r, _, col in written], [(4, "B"), (5, "B"), (6, "B"), (8, "B"), (9, "B")])
    check("every row of the tab now resolves",
          all(a.effective_id for a in live_actions), True)

    fake2 = FakeInstantly(_fixture_workspace(), silent_fields=("name",))
    silent_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    silent_stage = silent_ledger.stage("apply")
    by_id2, by_name2 = _views(fake2.campaigns_raw())
    renames = [a for a in plan(survivors, by_id2, by_name2) if a.action == "rename"]
    apply_actions(fake2, renames, silent_stage, sheet_id="fake",
                  write_cell=lambda *a, **k: None)
    check("a rename Instantly 2xx'd but never applied is verify_failed",
          {s.reason for s in silent_stage._stopped}, {"apply:verify_failed"})

    fake3 = FakeInstantly(_fixture_workspace(), fail_post="COPY PENDING")
    err_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    err_stage = err_ledger.stage("apply")
    by_id3, by_name3 = _views(fake3.campaigns_raw())
    content_rows = [a for a in plan(survivors, by_id3, by_name3)
                    if a.action == "create" and a.row.parts.approach == "content"]
    apply_actions(fake3, content_rows, err_stage, sheet_id="fake",
                  write_cell=lambda *a, **k: None)
    check("an unrecoverable create error is api_error",
          {s.reason for s in err_stage._stopped}, {"apply:api_error"})

    fake4 = FakeInstantly(_fixture_workspace())
    sheet_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    sheet_stage = sheet_ledger.stage("apply")
    by_id4, by_name4 = _views(fake4.campaigns_raw())
    adopts = [a for a in plan(survivors, by_id4, by_name4) if a.action == "adopt"]

    def _boom(*_a, **_k):
        raise RuntimeError("gsheets exited 1: permission denied")

    apply_actions(fake4, adopts, sheet_stage, sheet_id="fake", write_cell=_boom)
    check("a failed sheet write is sheet_write_failed",
          {s.reason for s in sheet_stage._stopped}, {"apply:sheet_write_failed"})

    print("\nthe whole instantly run, applied against the fake (convergence)")
    grid = read_fixture(fixture)
    converged = FakeInstantly(_fixture_workspace())
    cells: list[tuple] = []
    run = reconcile(converged, grid, apply=True, sheet_id="fake",
                    write_cell=lambda s, r, v, column=ID_COLUMN: cells.append((r, v, column)))
    check("every stage balances", run.ledger.balanced(), True)
    check("no 'copy' stage exists on the instantly path",
          "copy" not in [s["name"] for s in run.ledger.to_dict()], True)
    after = {c["row"]: c["reason"] for c in run.checks}
    check("nothing is left missing an id, sharing one, or misnamed, except the "
          "rows a human has to fix (a dead id, a lane with nothing to clone)",
          sorted(r for r, reason in after.items()
                 if reason in ("check:missing_id", "check:shared_id",
                               "check:name_mismatch")),
          [10, 11])
    check("a created content campaign is held by its placeholder, never routable",
          after[9], "check:copy_pending")
    check("the fixture's three pre-broken campaigns are still broken — an apply "
          "renames and creates, it does not configure",
          [after[15], after[16], after[17]],
          ["check:copy_pending", "check:vars_missing", "check:not_configured"])
    check("every other row passes",
          sorted(r for r, reason in after.items() if not reason),
          [2, 3, 4, 5, 6, 7, 8])
    check("adopting cleared the orphan, only the true stranger is left",
          [o["id"] for o in run.orphans], ["c-orphan"])
    check("no campaign was deleted",
          len(converged.campaigns_raw()) >= len(_fixture_workspace()), True)

    print("\nreport naming")
    check("default label keeps the tool name", run_label("campaign-reconcile", False),
          "campaign-reconcile")
    check("--apply is appended", run_label("campaign-reconcile", True),
          "campaign-reconcile-apply")
    check("a custom label is added, never substituted", run_label("dry-1", False),
          "campaign-reconcile-dry-1")

    # ══════════════════════════════════════════════════════ smartlead path

    print("\ncopy_doc contract sanity (real parser, synthetic doc)")
    specs = copy_doc.parse_text(_wp12_copy_doc_text())
    check("10 sections parsed (row 7 deliberately has none)", len(specs), 10)
    check("var rename applied inside the doc",
          "{{first_name}}" in specs["sales/Ops/L3/Head/11-250/owner-reporting-sl"]
          .steps[0].variants[0].subject, True)
    check("content section is copy_pending",
          specs["content/Ops/L2/Manager/11-250/content-sl"].copy_pending, True)
    check("podcast section has 3 steps, 3-2-2 variants (the real doc shape)",
          [len(s.variants) for s in specs["podcast/L4/Owner/11-250/podcast-sl"].steps],
          [3, 2, 2])
    check("personalization is unfillable, not unmapped",
          specs["sales/Leasing/L2/Manager/11-250/owner-report-sl"].unfillable_tokens,
          ("personalization",))
    check("an unknown token is unmapped",
          specs["sales/Maintenance/L2/Coordinator/11-250/unmapped-sl"].unmapped_tokens,
          ("someUnknownThing",))
    check("expected_vars renames through copy_doc.VAR_RENAMES",
          expected_vars(TabRow(2, "x", "id", ("firstName", "location"), ""), "smartlead"),
          ("first_name", "location"))
    check("expected_vars is a no-op on instantly",
          expected_vars(TabRow(2, "x", "id", ("firstName",), ""), "instantly"),
          ("firstName",))

    print("\nstage: copy — variant_policy=all (default)")
    sl_grid = read_fixture(sl_fixture)
    sl_all_rows, _ = tab_rows(sl_grid, id_index=COL_SMARTLEAD_ID)
    sl_survivors = table_stage(Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
                               .stage("table"), sl_all_rows)
    copy_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    # No `variant_policy=` — this is exactly what a bare call gets, and the
    # default is now `all` (decisions.md 2026-09-15 23:40: copy stays
    # verbatim, every variant included).
    copy_survivors, copy_refused = copy_stage(copy_ledger.stage("copy"), sl_survivors, specs)
    refused_by_row = {a.row.row: a.stop for a in copy_refused}
    check("no_section: row 7 has no doc entry", refused_by_row.get(7), "copy:no_section")
    check("copy_pending: row 6 (content) stopped",
          refused_by_row.get(6), "copy:copy_pending")
    check("row 8 (podcast, 3 multi-variant steps) now SURVIVES under the "
          "all default — no longer refused",
          refused_by_row.get(8), None)
    check("unmapped_variable: row 10 stopped",
          refused_by_row.get(10), "copy:unmapped_variable")
    check("unmapped_variable: row 12 stopped despite already holding an id",
          refused_by_row.get(12), "copy:unmapped_variable")
    check("survivors are exactly the clean rows (row 8's multi-variant copy "
          "is no longer a disqualifier)",
          sorted(r.row for r in copy_survivors), [2, 3, 4, 5, 8, 9, 11])
    copy_stage_obj = copy_ledger.stage("copy")
    check("copy stage balances", copy_stage_obj.to_dict()["arrived"],
          copy_stage_obj.to_dict()["passed"] + len(copy_stage_obj._stopped))
    flags_by_row = {f.id: f.reason for f in copy_stage_obj._flags}
    check("row 9 (personalization) is flagged, never stopped",
          "row9:sales/Leasing/L2/Manager/11-250/owner-report-sl" in
          [f.id for f in copy_stage_obj._flags if f.reason == "copy:unfillable_variable"],
          True)
    check("row 8 is never flagged copy:variants_dropped under all — nothing "
          "was dropped",
          any(f.id.startswith("row8:") and f.reason == "copy:variants_dropped"
              for f in copy_stage_obj._flags),
          False)

    print("\nstage: copy — variant_policy=refuse (kept for history, no "
          "longer the default)")
    refuse_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    refuse_survivors, refuse_refused = copy_stage(
        refuse_ledger.stage("copy"), sl_survivors, specs, variant_policy="refuse")
    refuse_refused_by_row = {a.row.row: a.stop for a in refuse_refused}
    check("multi_variant_unsupported: row 8 (podcast) stopped under refuse",
          refuse_refused_by_row.get(8), "copy:multi_variant_unsupported")
    check("survivors under refuse exclude row 8, same as the old default",
          sorted(r.row for r in refuse_survivors), [2, 3, 4, 5, 9, 11])

    print("\nstage: copy — variant_policy=first-only")
    fo_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    fo_survivors, fo_refused = copy_stage(fo_ledger.stage("copy"), sl_survivors, specs,
                                          variant_policy="first-only")
    check("podcast row 8 now survives (variants dropped, not refused)",
          8 in [r.row for r in fo_survivors], True)
    fo_flags = [f for f in fo_ledger.stage("copy")._flags if f.reason == "copy:variants_dropped"]
    check("row 8 flags the dropped variant subjects",
          any(f.id.startswith("row8:") and "A2" in f.detail for f in fo_flags), True)

    print("\nstage: copy — first-only must not drop the only occurrence of a "
          "required var (WP12 review fix, 2026-09-15)")
    drop_loc_name = "sales/Ops/L4/Owner/11-250/owner-reporting-drop-loc-sl"
    drop_loc_text = _copy_doc_section(
        drop_loc_name, tab_row=13, vars_="firstName, location",
        steps=[[("Hi {{firstName}}", "Results, no location mentioned here."),
               ("Hi {{firstName}} v2", "About {{location}} for you.")]])
    malformed_name = "sales/Maintenance/L4/Owner/11-250/broken-doc-sl"
    malformed_text = (
        f"### {malformed_name}\n\n"
        "Instantly id: `none`\n"
        "Tab row 14\n\n"
        "| field | value |\n|---|---|\n"
        "| status | Draft (0) |\n| senders | 5 |\n"
        "| bcc_list | crm@naironai.com |\n| text_only | true |\n"
        "| daily_limit | 100 |\n| email_gap | 12 |\n"
        "| delays per step | [0, 3] |\n"  # 2 delays, 1 **Step** block -> CopyDocError
        "| schedule window / timezone | 09:00–18:00 / America/Detroit |\n"
        "| required vars (tab) | firstName |\n\n"
        "**Step 1** (delay 0d)\n\n"
        "_Variant 1_\n```\nSubject: Hi {{firstName}}\n\nBody for {{firstName}}\n```\n\n"
    )
    # `parse_text_lenient`, not `parse_text`: proves the good section here
    # survives a trailing malformed one instead of the whole call raising
    # (that all-or-nothing behavior is `parse_text`'s own, separately
    # locked contract — see `test_copy_doc.py`).
    rvd_specs, rvd_errors = copy_doc.parse_text_lenient(drop_loc_text + "\n" + malformed_text)
    check("the good section still parses despite the trailing malformed one",
          drop_loc_name in rvd_specs, True)
    check("the malformed section is named in errors, not silently dropped",
          malformed_name in rvd_errors, True)

    rvd_rows = [
        TabRow(row=13, name=drop_loc_name, campaign_id="",
              required_vars=("firstName", "location"), live="FALSE"),
        TabRow(row=14, name=malformed_name, campaign_id="",
              required_vars=("firstName",), live="FALSE"),
    ]
    for r in rvd_rows:
        r.parts, _ = parse_name(r.name)
    rvd_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    rvd_survivors, rvd_refused = copy_stage(
        rvd_ledger.stage("copy"), rvd_rows, rvd_specs,
        variant_policy="first-only", copy_doc_errors=rvd_errors)
    rvd_by_row = {a.row.row: a.stop for a in rvd_refused}
    check("variant 1 alone loses the only {{location}}: refused, never built wrong",
          rvd_by_row.get(13), "copy:required_var_dropped")
    check("a malformed section is refused copy:malformed_section, not copy:no_section",
          rvd_by_row.get(14), "copy:malformed_section")
    check("neither row silently survives to be created", len(rvd_survivors), 0)

    print("\nstage: copy — content_copy=placeholder forces refusal regardless of the doc")
    ph_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    ph_survivors, ph_refused = copy_stage(ph_ledger.stage("copy"), sl_survivors, specs,
                                          content_copy="placeholder")
    ph_by_row = {a.row.row: a.stop for a in ph_refused}
    check("content row still refused, same reason, even with placeholder mode",
          ph_by_row.get(6), "copy:copy_pending")

    print("\nbuild_smartlead_config")
    clean_spec = specs["sales/Ops/L2/Manager/11-250/new-clean-sl"]
    cfg = build_smartlead_config(clean_spec)
    check("steps carry OUR after-semantics verbatim from spec.delays",
          [s.delay_after_days for s in cfg["steps"]], list(clean_spec.delays))
    check("no senders key", "senders" in cfg, False)
    check("no status key", "status" in cfg, False)
    check("settings forces plain text, the confirmed tracking spelling, and ESP matching on "
          "(adopted mailbox-fleet plan)",
          cfg["settings"], {"send_as_plain_text": True,
                            "track_settings": ["DONT_EMAIL_OPEN", "DONT_LINK_CLICK"],
                            "enable_ai_esp_matching": True})
    check("schedule carries the doc's window plus the resolved Monday-Friday "
          "days_of_the_week (§7 Q5 resolved 2026-09-16, the incident fix)",
          cfg["schedule"], {"timezone": clean_spec.timezone,
                            "days_of_the_week": [1, 2, 3, 4, 5],
                            "start_hour": clean_spec.schedule_start,
                            "end_hour": clean_spec.schedule_end,
                            "min_time_btw_emails": clean_spec.email_gap,
                            "max_new_leads_per_day": clean_spec.daily_limit})
    check("days_of_the_week is exactly SMARTLEAD_WEEKDAYS_MON_FRI",
          cfg["schedule"]["days_of_the_week"], list(smartlead.SMARTLEAD_WEEKDAYS_MON_FRI))

    podcast_spec = specs["podcast/L4/Owner/11-250/podcast-sl"]
    all_cfg = build_smartlead_config(podcast_spec)
    check("default (all) keeps every variant, document order, no exception",
          [len(s.variants) for s in all_cfg["steps"]], [3, 2, 2])
    check("default (all) preserves variant order within a step",
          [v.subject for v in all_cfg["steps"][0].variants],
          [v.subject for v in podcast_spec.steps[0].variants])
    try:
        build_smartlead_config(podcast_spec, variant_policy="refuse")
        check("multi-variant under refuse raises", "no exception", "ValueError")
    except ValueError:
        check("multi-variant under refuse raises", True, True)
    fo_cfg = build_smartlead_config(podcast_spec, variant_policy="first-only")
    check("first-only keeps exactly variant 1 per step",
          [len(s.variants) for s in fo_cfg["steps"]], [1, 1, 1])

    content_spec = specs["content/Ops/L2/Manager/11-250/content-sl"]
    delegated = build_create_body("content/Ops/L2/Manager/11-250/content-sl", None,
                                  placeholder=True, spec=content_spec)
    check("build_create_body delegates to build_smartlead_config when spec is given, "
          "and placeholder=True forces the literal placeholder",
          [(v.subject, v.body) for v in delegated["steps"][0].variants],
          [(COPY_PENDING, PLACEHOLDER_BODY)])

    print("\nFakeSmartlead: real assemble_campaign, no dangerous methods")
    workspace_json = json.loads(
        (Path(__file__).resolve().parent / "fixtures" / "wp12-smartlead-workspace.json")
        .read_text())
    fsl = FakeSmartlead(workspace_json)
    unchanged_view = view_from_smartlead(fsl.campaign("sl-unchanged"))
    check("assemble_campaign built a real Campaign with the BCC intersection",
          unchanged_view.bcc, (REQUIRED_BCC,))
    check("assemble_campaign's step count survived the round trip",
          unchanged_view.step_count, 1)
    for dangerous in ("activate", "add_lead", "assign_accounts", "_set_status"):
        check(f"FakeSmartlead has no {dangerous}", hasattr(fsl, dangerous), False)

    print("\nstage: match (smartlead)")
    sl_by_id, sl_by_name = _sl_views(fsl.campaigns())
    sl_actions_all = plan(copy_survivors, sl_by_id, sl_by_name, provider_name="smartlead")
    sl_got = {a.row.row: a.action for a in sl_actions_all}
    check("row 2 (K=sl-unchanged, name matches) is unchanged", sl_got[2], "unchanged")
    check("row 3 (K=sl-rename, name differs) is rename", sl_got[3], "rename")
    check("row 4 (blank K, exact name exists) is adopt", sl_got[4], "adopt")
    row4_planned = next(a for a in sl_actions_all if a.row.row == 4)
    check("row 4's adopt is flagged match:adopted_by_name",
          row4_planned.flag, "match:adopted_by_name")
    check("row 5 (blank K, no such campaign) is create", sl_got[5], "create")
    check("row 9 (blank K, no such campaign) is create", sl_got[9], "create")
    check("row 11 (K=sl-ghost-missing, not in workspace) is match:id_not_found",
          [a.stop for a in sl_actions_all if a.row.row == 11], ["match:id_not_found"])

    print("\nmatch:ambiguous_name — two smartlead campaigns share a row's exact "
          "name; by_name alone (setdefault, first wins) can't see the second one, "
          "so plan() must count off by_id instead")
    dup_name = "sales/Ops/L2/Manager/11-250/dup-name-sl"
    dup_row = TabRow(60, dup_name, "", ("firstName",), "FALSE")
    dup_row.parts, _ = parse_name(dup_name)
    dup_view_a = view_from_smartlead(Campaign(id="dup-a", name=dup_name, status="draft"))
    dup_view_b = view_from_smartlead(Campaign(id="dup-b", name=dup_name, status="draft"))
    dup_by_id = {"dup-a": dup_view_a, "dup-b": dup_view_b}
    dup_by_name = {dup_name: dup_view_a}  # exactly what reconcile() builds: first wins
    dup_actions = plan([dup_row], dup_by_id, dup_by_name, provider_name="smartlead")
    check("two same-named campaigns: the row stops match:ambiguous_name",
          (dup_actions[0].action, dup_actions[0].stop), ("stopped", "match:ambiguous_name"))
    check("an ambiguous row is never a create", dup_actions[0].action != "create", True)

    print("\nmatch:adopted_by_name — a genuinely unique name still adopts clean")
    uniq_name = "sales/Ops/L2/Manager/11-250/single-name-sl"
    uniq_row = TabRow(61, uniq_name, "", ("firstName",), "FALSE")
    uniq_row.parts, _ = parse_name(uniq_name)
    uniq_view = view_from_smartlead(Campaign(id="uniq-a", name=uniq_name, status="draft"))
    uniq_actions = plan([uniq_row], {"uniq-a": uniq_view}, {uniq_name: uniq_view},
                       provider_name="smartlead")
    check("a single matching campaign: adopt with the flag, never a create",
          (uniq_actions[0].action, uniq_actions[0].campaign_id, uniq_actions[0].flag),
          ("adopt", "uniq-a", "match:adopted_by_name"))

    print("\napply_actions (smartlead)")
    sl_apply_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    sl_apply_stage = sl_apply_ledger.stage("apply")
    sl_written: list[tuple] = []
    creates_and_more = [a for a in sl_actions_all if a.action in ("rename", "adopt", "create")]
    apply_actions(fsl, creates_and_more, sl_apply_stage, sheet_id="fake",
                  write_cell=lambda s, r, v, column=ID_COLUMN: sl_written.append((r, v, column)),
                  provider_name="smartlead", specs=specs)
    check("apply balances", sl_apply_stage.to_dict()["arrived"],
          sl_apply_stage.to_dict()["passed"] + len(sl_apply_stage._stopped))
    check("apply stopped nothing on the clean rows",
          [s.reason for s in sl_apply_stage._stopped], [])
    check("every write lands in column K",
          all(col == "K" for _, _, col in sl_written), True)
    check("no code path called activate/add_lead/assign_accounts/_set_status",
          [c for c in fsl.calls if c[0] in
           ("activate", "add_lead", "assign_accounts", "_set_status")], [])
    check("create_campaign was called with a real config (no senders/status key)",
          all("senders" not in c[2] and "status" not in c[2]
              for c in fsl.calls if c[0] == "create_campaign"), True)

    print("\napply_actions (smartlead) — adopt configures the remaining state, "
          "never creates")
    adopt_update_calls = [c for c in fsl.calls if c[0] == "update_campaign" and c[1] == "sl-adopt"]
    check("adopting row 4 (sl-adopt) wrote its schedule",
          len(adopt_update_calls) >= 1, True)
    check("the schedule write includes days_of_the_week (the incident's fix)",
          all("days_of_the_week" in c[2] for c in adopt_update_calls), True)
    check("adopt's read-back diff (config['settings'].items() vs live_raw.get(field)) "
          "patches enable_ai_esp_matching on since the live campaign lacked it "
          "(adopted mailbox-fleet plan — Smartlead's ESP matching is a preference, "
          "not a hard filter, so this must actually turn on)",
          any(c[2].get("enable_ai_esp_matching") is True for c in adopt_update_calls), True)
    check("no create_campaign call was ever made for the adopted row",
          any(c[0] == "create_campaign" and c[1] == "sl-adopt" for c in fsl.calls), False)
    check("no set_sequence call: row 4's live sequence already matches the copy doc",
          [c for c in fsl.calls if c[0] == "set_sequence" and c[1] == "sl-adopt"], [])
    row4_applied = next(a for a in creates_and_more if a.row.row == 4)
    check("row 4's applied_id is the adopted campaign, not a fresh one",
          row4_applied.applied_id, "sl-adopt")

    print("\napply_actions (smartlead) — incomplete build")
    inc_fake = FakeSmartlead(workspace_json, incomplete="new-clean-sl")
    inc_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    inc_stage = inc_ledger.stage("apply")
    row5_action = next(a for a in sl_actions_all if a.row.row == 5)
    incomplete_list: list[dict] = []
    apply_actions(inc_fake, [row5_action], inc_stage, sheet_id="fake",
                  write_cell=lambda *a, **k: (_ for _ in ()).throw(
                      AssertionError("must never write an id back on an incomplete build")),
                  provider_name="smartlead", specs=specs, incomplete=incomplete_list)
    check("incomplete build stops apply:incomplete_build",
          {s.reason for s in inc_stage._stopped}, {"apply:incomplete_build"})
    check("the incomplete list records the half-built campaign",
          incomplete_list, [{"row": 5, "name": "sales/Ops/L2/Manager/11-250/new-clean-sl",
                             "id": "fake-1", "problems": ["sequence delays did not round-trip"]}])

    print("\napply_actions (smartlead) — rename unsupported degrades to create")
    ru_fake = FakeSmartlead(workspace_json, rename_unsupported=True)
    ru_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    ru_stage = ru_ledger.stage("apply")
    ru_written: list[tuple] = []
    row3_action = next(a for a in sl_actions_all if a.row.row == 3)
    apply_actions(ru_fake, [row3_action], ru_stage, sheet_id="fake",
                  write_cell=lambda s, r, v, column=ID_COLUMN: ru_written.append((r, v, column)),
                  provider_name="smartlead", specs=specs)
    check("a rename Smartlead can't apply degrades to a create, never raises",
          row3_action.action, "create")
    check("apply passed the degraded row", [s.reason for s in ru_stage._stopped], [])
    check("the new campaign's id was written back, not the old one",
          ru_written[0][1] != "sl-rename", True)

    print("\napply_actions (smartlead) — a generic rename failure stops the row, "
          "never escapes (WP12 review fix, 2026-09-15)")
    fr_fake = FakeSmartlead(workspace_json, fail_rename="triage-escalation-sl")
    fr_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    fr_stage = fr_ledger.stage("apply")
    # A fresh `plan()` call, not the already-mutated `row3_action` above —
    # `plan` is pure, so this reruns it to get an unconsumed "rename" Action
    # for the same row.
    fr_actions_all = plan(copy_survivors, sl_by_id, sl_by_name, provider_name="smartlead")
    fr_row3_action = next(a for a in fr_actions_all if a.row.row == 3)
    check("row 3 is still a plain rename before this apply", fr_row3_action.action, "rename")
    apply_actions(fr_fake, [fr_row3_action], fr_stage, sheet_id="fake",
                  write_cell=lambda *a, **k: (_ for _ in ()).throw(
                      AssertionError("must never write an id back on a failed rename")),
                  provider_name="smartlead", specs=specs)
    check("a SmartleadError off the rename stops the row, exactly like Instantly's branch",
          [s.reason for s in fr_stage._stopped], ["apply:api_error"])
    check("apply_actions itself never raises — this call already returned", True, True)

    print("\ncheck_stage: incomplete-build override, same run")
    check_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    check_stg = check_ledger.stage("check")
    row5_after_incomplete = dataclasses.replace(row5_action, applied_id=None)
    check_results = check_stage(check_stg, [row5_after_incomplete], {},
                                provider_name="smartlead", incomplete=incomplete_list)
    check("a row this run's apply half-built reports incomplete_build, not missing_id",
          check_results[0]["reason"], "check:incomplete_build")

    print("\nthe whole smartlead run, applied against the fake (convergence)")
    sl_converged = FakeSmartlead(workspace_json)
    sl_cells: list[tuple] = []
    sl_run = reconcile(sl_converged, sl_grid, apply=True, sheet_id="fake",
                       write_cell=lambda s, r, v, column=ID_COLUMN: sl_cells.append((r, v, column)),
                       provider_name="smartlead", specs=specs)
    check("every stage balances", sl_run.ledger.balanced(), True)
    check("a 'copy' stage exists on the smartlead path",
          "copy" in [s["name"] for s in sl_run.ledger.to_dict()], True)
    sl_after = {c["row"]: c["reason"] for c in sl_run.checks}
    sl_detail = {c["row"]: c["detail"] for c in sl_run.checks}
    check("rows 6/7/10 never got an id: refused before match ever ran",
          all(sl_after[r] == "check:missing_id" for r in (6, 7, 10)), True)
    check("row 7 (no_section) also missing_id", sl_after[7], "check:missing_id")
    check("row 11 (dead id) still id_not_found at match, missing_id at check",
          sl_after[11], "check:missing_id")
    check("row 12 (copy-refused, stale id from a cleaner run) never passes "
          "check even though its live campaign is otherwise fully built — "
          "an upstream refusal is never overridden by the live read (WP12 "
          "review finding, 2026-09-15)",
          sl_after[12], "check:upstream_refused")
    check("row 12's check detail names the copy-stage refusal it inherited",
          "copy:unmapped_variable" in sl_detail[12], True)
    check("rows 2/3/4 (unchanged/rename/adopt of a fully-configured campaign) pass clean",
          [sl_after[2], sl_after[3], sl_after[4]], ["", "", ""])
    check("freshly created rows 5/8/9 correctly flag not_configured — no senders "
          "assigned yet is WP13's job, not a defect in this package (row 8, "
          "3 multi-variant steps, now reaches create/apply under the all "
          "default instead of being refused at copy)",
          [sl_after[5], sl_after[8], sl_after[9]],
          ["check:not_configured", "check:not_configured", "check:not_configured"])
    row8_cid = next(c["id"] for c in sl_run.checks if c["row"] == 8)
    row8_view = view_from_smartlead(sl_converged.campaign(row8_cid))
    check("row 8's freshly created campaign round-trips its 3-2-2 variant "
          "shape end to end (build_smartlead_config -> FakeSmartlead.create_"
          "campaign -> view_from_smartlead)",
          [len(s.variants) for s in row8_view.steps], [3, 2, 2])
    check("no write in this whole run ever touched column B",
          all(col != "B" for _, _, col in sl_cells), True)
    check("every id write landed in column K",
          all(col == "K" for _, _, col in sl_cells), True)

    print("\nWP12 incident replay (2026-09-16): 35 rows, every column K "
          "blank, every campaign already exists DRAFTED with a real "
          "sequence but NO schedule at all — exactly the state tonight's "
          "--apply left behind when the schedule write 400'd on every one "
          "of the 35 campaigns it had just created. A naive re-run would "
          "create 35 duplicates; this run must adopt all 35 instead, then "
          "converge to zero creates on a second pass.")

    def _incident_name(i: int) -> str:
        return f"sales/Ops/L2/Manager/11-250/incident-{i:02d}-sl"

    incident_doc = "\n".join(
        _copy_doc_section(_incident_name(i), tab_row=100 + i, vars_="firstName",
                          steps=[[("Hi {{firstName}}", "Body {{firstName}}")]])
        for i in range(1, 36)
    )
    incident_specs = copy_doc.parse_text(incident_doc)
    check("35 incident sections parsed", len(incident_specs), 35)

    incident_header = ["name", "instantly_id", "niche", "sub-niche", "target_level",
                       "persona", "Employee_range", "use-case", "required vars",
                       "live", "Smartlead id"]
    incident_grid = [incident_header] + [
        [_incident_name(i), "", "Property Management", "Third-party PM", "L2",
         "Manager", "11-250", f"incident-{i:02d}-sl", "firstName", "FALSE", ""]
        for i in range(1, 36)
    ]

    incident_workspace = {"campaigns": [
        {
            "campaign": {
                "id": f"incident-{i:02d}",
                "name": _incident_name(i),
                "status": "DRAFTED",
                # Deliberately no send_as_plain_text / track_settings /
                # scheduler_cron_value at all: this IS tonight's real state
                # — sequences landed, the schedule write never did.
            },
            "sequences": [{
                "seq_number": 1,
                "seq_delay_details": {"delay_in_days": 0},
                "sequence_variants": [{"subject": "Hi {{first_name}}",
                                       "email_body": "Body {{first_name}}"}],
            }],
            "email_accounts": [],
        }
        for i in range(1, 36)
    ]}
    incident_fake = FakeSmartlead(incident_workspace)

    def _incident_write(sheet_id, row_number, value, column=ID_COLUMN):
        incident_grid[row_number - 1][COL_SMARTLEAD_ID] = value

    incident_pass1 = reconcile(incident_fake, incident_grid, apply=True, sheet_id="fake",
                              write_cell=_incident_write, provider_name="smartlead",
                              specs=incident_specs)
    check("pass 1: every stage balances", incident_pass1.ledger.balanced(), True)
    check("pass 1: all 35 rows adopt", sorted(
        a.row.row for a in incident_pass1.actions if a.action == "adopt"),
        list(range(2, 37)))
    check("pass 1: zero create_campaign calls against the fake",
          [c for c in incident_fake.calls if c[0] == "create_campaign"], [])
    check("pass 1: every row flagged match:adopted_by_name",
          all(a.flag == "match:adopted_by_name"
              for a in incident_pass1.actions if a.action == "adopt"), True)
    check("pass 1: every row's schedule write included days_of_the_week "
          "(the incident's actual fix)",
          all(any(c[0] == "update_campaign" and c[1] == f"incident-{i:02d}"
                  and "days_of_the_week" in c[2] for c in incident_fake.calls)
              for i in range(1, 36)),
          True)
    check("pass 1: every id landed in column K on the grid itself",
          [incident_grid[i][COL_SMARTLEAD_ID] for i in range(1, 36)],
          [f"incident-{i:02d}" for i in range(1, 36)])
    check("pass 1: orphans stage lists none of the 35 adopted campaigns",
          [o["id"] for o in incident_pass1.orphans], [])

    calls_before_pass2 = len(incident_fake.calls)
    incident_pass2 = reconcile(incident_fake, incident_grid, apply=True, sheet_id="fake",
                              write_cell=_incident_write, provider_name="smartlead",
                              specs=incident_specs)
    check("pass 2: every stage balances", incident_pass2.ledger.balanced(), True)
    check("pass 2 (K now populated): every row reads unchanged, not adopt",
          {a.action for a in incident_pass2.actions}, {"unchanged"})
    pass2_new_calls = incident_fake.calls[calls_before_pass2:]
    check("pass 2: zero create_campaign calls",
          [c for c in pass2_new_calls if c[0] == "create_campaign"], [])
    check("pass 2: zero writes of any kind (create/rename/update/set_sequence) — "
          "converged, nothing left to configure or adopt, only reads happen",
          [c for c in pass2_new_calls
           if c[0] in ("create_campaign", "rename_campaign", "update_campaign", "set_sequence")],
          [])

    print("\nvariant round trip: 2-variant sales / 3-2-2 podcast / 3-1-1 "
          "content all reach apply and pass check under variant_policy=all")
    two_var_name = "sales/Ops/L2/Manager/11-250/two-variant-sl"
    two_var_text = _copy_doc_section(
        two_var_name, tab_row=15, vars_="firstName",
        steps=[[("Hi {{firstName}} A", "Body A for {{firstName}}"),
               ("Hi {{firstName}} B", "Body B for {{firstName}}")]])
    content_311_name = "content/Ops/L2/Manager/11-250/three-one-one-sl"
    content_311_text = _copy_doc_section(
        content_311_name, tab_row=16, vars_="firstName",
        delays=[3, 5, 0],
        steps=[
            [("C1a {{firstName}}", "Body 1a"),
             ("C1b {{firstName}}", "Body 1b"),
             ("C1c {{firstName}}", "Body 1c")],
            [("C2 {{firstName}}", "Body 2")],
            [("C3 {{firstName}}", "Body 3")],
        ])
    variant_extra_specs = copy_doc.parse_text(two_var_text + "\n" + content_311_text)
    two_var_spec = variant_extra_specs[two_var_name]
    content_311_spec = variant_extra_specs[content_311_name]
    check("the 2-variant sales section really is 1 step, 2 variants",
          [len(s.variants) for s in two_var_spec.steps], [2])
    check("the 3-1-1 content section really is 3 steps, 3-1-1 variants",
          [len(s.variants) for s in content_311_spec.steps], [3, 1, 1])

    v_specs = dict(specs)
    v_specs[two_var_name] = two_var_spec
    v_specs[content_311_name] = content_311_spec

    def _v_row(n: int, name: str, vars_: tuple) -> TabRow:
        r = TabRow(n, name, "", vars_, "FALSE")
        r.parts, _ = parse_name(name)
        return r

    v_rows = [
        _v_row(15, two_var_name, ("firstName",)),
        _v_row(16, content_311_name, ("firstName",)),
        _v_row(8, "podcast/L4/Owner/11-250/podcast-sl", ("firstName", "outreach_hook")),
    ]
    v_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    v_survivors, v_refused = copy_stage(v_ledger.stage("copy"), v_rows, v_specs)
    check("all three multi-variant rows survive copy under variant_policy=all",
          sorted(r.row for r in v_survivors), [8, 15, 16])
    check("copy refused none of them", v_refused, [])

    v_fake = FakeSmartlead({"campaigns": []})
    v_actions = plan(v_survivors, {}, {}, provider_name="smartlead")
    check("all three are creates against an empty workspace",
          {a.action for a in v_actions}, {"create"})
    v_apply_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    v_apply_stage = v_apply_ledger.stage("apply")
    v_cells: list[tuple] = []
    apply_actions(v_fake, v_actions, v_apply_stage, sheet_id="fake",
                  write_cell=lambda s, r, val, column=ID_COLUMN: v_cells.append((r, val, column)),
                  provider_name="smartlead", specs=v_specs)
    check("apply stopped none of the three multi-variant creates",
          [s.reason for s in v_apply_stage._stopped], [])

    # Simulate WP13 (out of this package's scope) having already assigned a
    # sender pool and BCC — isolates the multi-variant round trip from
    # check:not_configured, a separate concern already covered above.
    for _row, cid, _col in v_cells:
        live = v_fake._campaigns[cid]
        v_fake._campaigns[cid] = dataclasses.replace(
            live, bcc=(REQUIRED_BCC,), senders=("mailbox@naironai.com",), text_only=True)

    v_check_by_id = {cid: view_from_smartlead(v_fake.campaign(cid)) for _row, cid, _col in v_cells}
    v_check_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    v_check_results = check_stage(v_check_ledger.stage("check"), v_actions, v_check_by_id,
                                  provider_name="smartlead", specs=v_specs)
    v_reasons_by_row = {c["row"]: c["reason"] for c in v_check_results}
    check("2-variant sales, 3-2-2 podcast, and 3-1-1 content all pass check "
          "once sending is configured — proves the multi-variant round trip, "
          "not just that a campaign got created",
          {v_reasons_by_row[15], v_reasons_by_row[16], v_reasons_by_row[8]}, {""})

    print("\ncheck:variants_mismatch: a full read-back passes, a dropped "
          "variant fails with a closed reason")
    row15_cid = next(cid for _row, cid, _col in v_cells if _row == 15)
    intact_view = v_check_by_id[row15_cid]
    check("the 2-variant sales campaign's live read carries both variants",
          len(intact_view.steps[0].variants), 2)
    dropped_step = Step(delay_after_days=intact_view.steps[0].delay_after_days,
                        variants=intact_view.steps[0].variants[:1])
    dropped_view = dataclasses.replace(intact_view, steps=(dropped_step,))
    row15_spec = v_specs[two_var_name]
    row15_row = next(r for r in v_rows if r.row == 15)
    ok_reason, ok_detail = judge_check(
        row15_row, row15_cid, intact_view, None, provider_name="smartlead",
        spec=row15_spec, variant_policy="all")
    check("a full 2-of-2 variant read-back passes check", (ok_reason, ok_detail), ("", ""))
    bad_reason, bad_detail = judge_check(
        row15_row, row15_cid, dropped_view, None, provider_name="smartlead",
        spec=row15_spec, variant_policy="all")
    check("a live campaign missing one of its two variants fails "
          "check:variants_mismatch, not a silent pass",
          bad_reason, "check:variants_mismatch")
    check("the mismatch detail names the step and the variant count",
          "step 1" in bad_detail and "variant" in bad_detail, True)

    print("\nreconcile: dry run after a real apply shows an empty check stage "
          "for everything that was ever actually creatable")
    sl_dry_grid = [list(r) for r in sl_grid]
    for r, v, _col in sl_cells:
        sl_dry_grid[r - 1][COL_SMARTLEAD_ID] = v
    sl_dry_run = reconcile(sl_converged, sl_dry_grid, apply=False, sheet_id="fake",
                           provider_name="smartlead", specs=specs)
    dry_after = {c["row"]: c["reason"] for c in sl_dry_run.checks}
    check("re-running dry reproduces the same verdicts for the resolvable rows",
          [dry_after[2], dry_after[3], dry_after[4]], ["", "", ""])

    print("\nrouting vs configured: two verdicts, not one (2026-09-16 — "
          "wp12-verify-adopt printed ROUTING TEST FAILED 35 of 35 when "
          "every row was in fact one correctly named campaign with real "
          "copy, only missing senders)")

    def _rt_name(i: int) -> str:
        return f"sales/Ops/L2/Manager/11-250/routing-{i:02d}-sl"

    def _rt_row(n: int, name: str, cid: str, vars_: tuple) -> TabRow:
        r = TabRow(n, name, cid, vars_, "FALSE")
        r.parts, _ = parse_name(name)
        return r

    # A fake workspace of 35 campaigns, each correctly named and carrying
    # real copy (the required var renders in the blob), but with no
    # senders/BCC/plain-text configured — exactly WP12's real 2026-09-15
    # state, blocked on WP13's mailbox pool. The row's own `campaign_id`
    # (column K) already carries the id, so `effective_id` resolves it
    # with no apply needed.
    rt_rows = [_rt_row(300 + i, _rt_name(i), f"rt-{i:02d}", ("firstName",))
              for i in range(1, 36)]
    rt_actions = [Action(row=r, action="unchanged", campaign_id=r.campaign_id)
                 for r in rt_rows]
    rt_by_id = {
        f"rt-{i:02d}": CheckView(
            id=f"rt-{i:02d}", name=_rt_name(i), status="DRAFTED",
            copy_blob='[{"variants": [{"subject": "Hi {{first_name}}", '
                      '"body": "Body {{first_name}}"}]}]',
            step_count=1, bcc=(), text_only=False, senders=(), raw={})
        for i in range(1, 36)
    }
    rt_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    rt_checks = check_stage(rt_ledger.stage("check"), rt_actions, rt_by_id,
                            provider_name="smartlead")
    check("every one of the 35 fake rows stops check:not_configured "
          "(no senders — correctly named, correct copy)",
          {c["reason"] for c in rt_checks}, {"check:not_configured"})
    rt_verdict = routing_verdict(rt_checks)
    check("routing: 35 of 35 passed — a bare check:not_configured never "
          "breaks routing",
          (rt_verdict["routing"]["passed"], rt_verdict["routing"]["total"]), (35, 35))
    check("routing carries none of the not_configured stops as reasons",
          rt_verdict["routing"]["reasons"], {})
    check("configured: 0 of 35 passed — senders are still missing",
          (rt_verdict["configured"]["passed"], rt_verdict["configured"]["total"]), (0, 35))
    check("configured carries all 35 not_configured stops",
          rt_verdict["configured"]["reasons"], {"check:not_configured": 35})
    check("exit code without --routing-only is 1 (not configured to send)",
          verdict_exit_code(rt_verdict, routing_only=False), 1)
    check("exit code with --routing-only is 0 (routing is fine)",
          verdict_exit_code(rt_verdict, routing_only=True), 0)

    # One of the 35 has drifted to a different live name — a real routing
    # defect, not a configuration one.
    rt_by_id_misnamed = dict(rt_by_id)
    rt_by_id_misnamed["rt-05"] = dataclasses.replace(
        rt_by_id["rt-05"], name=_rt_name(5) + "-renamed-by-hand")
    rt_ledger2 = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    rt_checks2 = check_stage(rt_ledger2.stage("check"), rt_actions, rt_by_id_misnamed,
                             provider_name="smartlead")
    rt_verdict2 = routing_verdict(rt_checks2)
    check("one misnamed campaign: routing 34 of 35 passed",
          (rt_verdict2["routing"]["passed"], rt_verdict2["routing"]["total"]), (34, 35))
    check("the one routing failure is name_mismatch, counted once",
          rt_verdict2["routing"]["reasons"], {"check:name_mismatch": 1})
    check("configured also drops to 33 of 35 — 34 still not_configured, "
          "1 now name_mismatch instead",
          (rt_verdict2["configured"]["passed"], rt_verdict2["configured"]["total"]), (0, 35))
    check("configured reasons show both stop codes",
          rt_verdict2["configured"]["reasons"],
          {"check:not_configured": 34, "check:name_mismatch": 1})
    check("exit code without --routing-only is 1", verdict_exit_code(rt_verdict2, routing_only=False), 1)
    check("exit code with --routing-only is also 1 — routing itself failed",
          verdict_exit_code(rt_verdict2, routing_only=True), 1)

    print("\nheyreach: name grammar")
    li_good, li_why = parse_name("li/podcast/L4/Owner/no-note")
    check("li/ 5 tokens parse", (li_good, li_why),
          (Name("podcast", None, "L4", "Owner", "", "podcast",
               channel=CHANNEL_LINKEDIN, note="no-note"), ""))
    check("li/ approach echoed as use_case", li_good.use_case, "podcast")
    check("li/ channel is LinkedIn", li_good.channel, CHANNEL_LINKEDIN)
    for bad in ("li/podcast/L4/Owner", "li/podcast/L4/Owner/no-note/extra",
               "li/outbound/L4/Owner/no-note", "li/podcast/L9/Owner/no-note",
               "li/podcast/L4/Owner Name/no-note", "li/podcast/L4/Owner/maybe"):
        check(f"bad li/ name rejected: {bad!r}", parse_name(bad)[0], None)
    check("email grammar untouched: channel defaults to Email",
          parse_name("sales/Ops/L3/Head/11-250/x")[0].channel, CHANNEL_EMAIL)
    check("email grammar untouched: note defaults to None",
          parse_name("sales/Ops/L3/Head/11-250/x")[0].note, None)

    long_name = "li/mentorship/L4/" + ("Owner" * 8) + "/no-note"
    check("50-char stop fixture name is actually over the cap",
          len(long_name) > HEYREACH_NAME_MAX, True)
    long_row = TabRow(row=99, name=long_name, campaign_id="", required_vars=(), live="FALSE")
    hr_len_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    hr_len_survivors = table_stage(hr_len_ledger.stage("table"), [long_row],
                                   provider_name="heyreach")
    check("over-length li/ name stops table:name_too_long", hr_len_survivors, [])
    check("...with the right reason",
          hr_len_ledger.stage("table")._stopped[0].reason, "table:name_too_long")
    same_name_smartlead = table_stage(
        Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("table"),
        [dataclasses.replace(long_row, row=100)], provider_name="smartlead")
    check("the same long name is NOT length-checked on a non-heyreach run",
          len(same_name_smartlead), 1)

    print("\nheyreach: channel filter and tab parsing")
    li_fixture = Path(__file__).resolve().parent / "fixtures" / "wpl3-campaigns-tab-linkedin.csv"
    li_grid = read_fixture(li_fixture)
    li_rows, li_blanks = tab_rows(li_grid, id_index=COL_HEYREACH_ID)
    check("linkedin tab fixture: 15 data rows, 1 blank separator (row 10)",
          (len(li_rows), li_blanks), (15, 1))
    li_by_name = {r.name: r for r in li_rows}
    check("a li/ row reads channel LinkedIn",
          li_by_name["li/mentorship/L4/Owner/no-note"].channel, "LinkedIn")
    check("a blank-channel email row reads as Email via row_channel",
          row_channel(li_by_name["content/Ops/L2/Manager/11-250/content"]), CHANNEL_EMAIL)
    check("an empty-M li/ row's campaign_id reads column M as blank",
          li_by_name["li/podcast/L4/Owner/no-note"].campaign_id, "")
    check("a populated-M li/ row's campaign_id reads column M",
          li_by_name["li/mentorship/L4/Owner/no-note"].campaign_id, "hr-rename")

    email_kept, email_excluded = select_channel(li_rows, CHANNEL_EMAIL)
    li_kept, li_excluded = select_channel(li_rows, CHANNEL_LINKEDIN)
    check("channel filter, Email: keeps exactly the 2 Email rows (14, 15)",
          sorted(r.row for r in email_kept), [14, 15])
    check("channel filter, Email: excludes the 13 LinkedIn rows", len(email_excluded), 13)
    check("channel filter, LinkedIn: keeps exactly the 13 li/ rows", len(li_kept), 13)
    check("channel filter, LinkedIn: excludes the 2 Email rows (14, 15)",
          sorted(r["row"] for r in li_excluded), [14, 15])
    check("excluded entries carry row/name/channel, never only a tally",
          set(li_excluded[0].keys()), {"row", "name", "channel"})

    print("\nheyreach: regression — a smartlead selection over the SAME "
          "fixture still sees only the Email rows (protects WP12's 35/35)")
    sl_kept, _ = select_channel(li_rows, channel_for("smartlead"))
    check("smartlead channel selection over the linkedin fixture: 2 rows (14, 15)",
          sorted(r.row for r in sl_kept), [14, 15])

    print("\nheyreach: linkedin_copy_stage, direct")

    def _li_row(name, required_vars=()):
        return TabRow(row=1, name=name, campaign_id="", required_vars=required_vars, live="FALSE")

    lc_specs, _ = copy_doc.parse_linkedin_text_lenient(
        _linkedin_copy_section("li/sales/L3/Ops/no-note", messages=["ok body"]))
    _, no_section_refused = linkedin_copy_stage(
        Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("copy"),
        [_li_row("li/podcast/L4/Owner/no-note")], lc_specs)
    check("no matching section -> copy:no_section", no_section_refused[0].stop, "copy:no_section")

    bad_text = ("## li/sales/L3/Ops/no-note\n\n**Request**\n```\n"
               "(blank — no note, plain connection request)\n```\n")
    good_text = _linkedin_copy_section("li/content/L2/Manager/no-note", messages=["fine"])
    mixed_specs, mixed_errors = copy_doc.parse_linkedin_text_lenient(bad_text + "\n" + good_text)
    check("a broken section is isolated, the good one still parses",
          (list(mixed_errors.keys()), list(mixed_specs.keys())),
          (["li/sales/L3/Ops/no-note"], ["li/content/L2/Manager/no-note"]))
    _, malformed_refused = linkedin_copy_stage(
        Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("copy"),
        [_li_row("li/sales/L3/Ops/no-note")], mixed_specs, copy_doc_errors=mixed_errors)
    check("a section IN copy_doc_errors -> copy:malformed_section",
          malformed_refused[0].stop, "copy:malformed_section")

    na_specs, _ = copy_doc.parse_linkedin_text_lenient(
        _linkedin_copy_section("li/sales/L3/Ops/no-note", messages=["ok body"], approved="no"))
    _, na_refused = linkedin_copy_stage(
        Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("copy"),
        [_li_row("li/sales/L3/Ops/no-note")], na_specs)
    check("Approve: no -> copy:not_approved", na_refused[0].stop, "copy:not_approved")
    check("detail carries the approval note verbatim", na_refused[0].detail, "no")

    # copy:missing_message — hand-built: the REAL parser structurally
    # cannot produce fewer than 2 messages (it raises first, landing the
    # section in copy_doc_errors instead), so this proves the defensive
    # guard directly rather than through a doc text that could never
    # reach it (same posture as WP12's now-removed copy:no_steps note).
    mm_spec = copy_doc.LinkedInSpec(
        name="li/sales/L3/Ops/no-note", approved=True, approval_note="yes",
        messages=(copy_doc.LinkedInMessage(kind=copy_doc.LINKEDIN_REQUEST, index=0,
                                           body="", delay_after_days=0, delay_explicit=False),),
        note_chars=0, has_note=False, copy_pending=False, known_tokens=(),
        unmapped_tokens=(), unfillable_tokens=(), delays_defaulted=False)
    _, mm_refused = linkedin_copy_stage(
        Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("copy"),
        [_li_row("li/sales/L3/Ops/no-note")], {"li/sales/L3/Ops/no-note": mm_spec})
    check("fewer than 2 messages -> copy:missing_message", mm_refused[0].stop, "copy:missing_message")

    cp_specs, _ = copy_doc.parse_linkedin_text_lenient(
        _linkedin_copy_section("li/sales/L3/Ops/no-note", messages=["COPY PENDING for this one"]))
    _, cp_refused = linkedin_copy_stage(
        Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("copy"),
        [_li_row("li/sales/L3/Ops/no-note")], cp_specs)
    check("COPY PENDING literal -> copy:copy_pending", cp_refused[0].stop, "copy:copy_pending")

    um_specs, _ = copy_doc.parse_linkedin_text_lenient(
        _linkedin_copy_section("li/sales/L3/Ops/no-note",
                              messages=["weird token {{someUnknownThing}}"]))
    _, um_refused = linkedin_copy_stage(
        Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("copy"),
        [_li_row("li/sales/L3/Ops/no-note")], um_specs)
    check("unmapped token -> copy:unmapped_variable", um_refused[0].stop, "copy:unmapped_variable")

    rv_specs, _ = copy_doc.parse_linkedin_text_lenient(
        _linkedin_copy_section("li/sales/L3/Ops/no-note", messages=["no company name in here"]))
    _, rv_refused = linkedin_copy_stage(
        Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("copy"),
        [_li_row("li/sales/L3/Ops/no-note", required_vars=("company_name",))], rv_specs)
    check("required var never appears -> copy:required_var_dropped",
          rv_refused[0].stop, "copy:required_var_dropped")

    long_note = "x" * (copy_doc.LINKEDIN_NOTE_MAX + 1)
    nt_specs, _ = copy_doc.parse_linkedin_text_lenient(
        _linkedin_copy_section("li/sales/L3/Ops/note", note=long_note, messages=["ok body"]))
    _, nt_refused = linkedin_copy_stage(
        Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("copy"),
        [_li_row("li/sales/L3/Ops/note")], nt_specs)
    check(f"note over {copy_doc.LINKEDIN_NOTE_MAX} chars -> copy:note_too_long",
          nt_refused[0].stop, "copy:note_too_long")

    # WPL3 review fix (2026-09-17): LINKEDIN_NOTE_MAX itself used to be 300,
    # 20 characters above heyreach.py's real CONNECTION_NOTE_MAX (280) — a
    # note this stage waved through at 281-300 chars would 400 at apply
    # time instead of stopping cleanly here. Pin the constant so a future
    # transcription slip is caught by this suite, not live.
    check("LINKEDIN_NOTE_MAX matches HeyReach's real 280-char connection-note cap",
          copy_doc.LINKEDIN_NOTE_MAX, 280)
    boundary_specs, _ = copy_doc.parse_linkedin_text_lenient(
        _linkedin_copy_section("li/sales/L3/Ops/note", note="x" * 280, messages=["ok body"]))
    _, boundary_refused = linkedin_copy_stage(
        Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("copy"),
        [_li_row("li/sales/L3/Ops/note")], boundary_specs)
    check("a 280-char note (exactly at cap) is not refused as too long", boundary_refused, [])

    print("\nheyreach: copy:note_arm_mismatch — the note/no-note split test is "
          "actually validated (WPL3 review fix, 2026-09-17)")
    # A `/note` row whose Request block was blanked (or left as the doc's
    # own placeholder) used to pass clean and get flagged
    # `copy:no_note_request` — the WRONG reason, naming an arm the row
    # itself never claimed.
    blanked_note_specs, _ = copy_doc.parse_linkedin_text_lenient(
        _linkedin_copy_section("li/sales/L3/Ops/note", messages=["ok body"]))
    _, blanked_note_refused = linkedin_copy_stage(
        Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("copy"),
        [_li_row("li/sales/L3/Ops/note")], blanked_note_specs)
    check("a /note row with a blanked Request block stops, never passes clean",
          len(blanked_note_refused), 1)
    check("...with the real reason", blanked_note_refused[0].stop, "copy:note_arm_mismatch")
    # The symmetric case: a `/no-note` row whose Request block carries a
    # real note body — equally unchecked before this fix.
    surprise_note_specs, _ = copy_doc.parse_linkedin_text_lenient(
        _linkedin_copy_section("li/sales/L3/Ops/no-note",
                              note="{{first_name}}, would love to connect.",
                              messages=["ok body"]))
    _, surprise_note_refused = linkedin_copy_stage(
        Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("copy"),
        [_li_row("li/sales/L3/Ops/no-note")], surprise_note_specs)
    check("a /no-note row with a real note body also stops",
          len(surprise_note_refused), 1)
    check("...with the real reason", surprise_note_refused[0].stop, "copy:note_arm_mismatch")
    # A row whose name never parses (direct-call caller skipped table_stage)
    # is not this check's problem — the arm check is skipped, not raised.
    unparseable_specs, _ = copy_doc.parse_linkedin_text_lenient(
        _linkedin_copy_section("li/sales/L3/Ops/note", messages=["ok body"]))
    _, unparseable_refused = linkedin_copy_stage(
        Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("copy"),
        [TabRow(row=1, name="not-a-real-name", campaign_id="", required_vars=(), live="FALSE")],
        {"not-a-real-name": blanked_note_specs["li/sales/L3/Ops/note"]})
    check("an unparseable row name never raises out of the arm check",
          [a.stop for a in unparseable_refused], [])

    fl_specs, _ = copy_doc.parse_linkedin_text_lenient(
        _linkedin_copy_section("li/sales/L3/Ops/no-note",
                              messages=["body with {{personalization}} in it",
                                       "second message body"],
                              approved=None))
    fl_stage = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("copy")
    fl_survivors, fl_refused = linkedin_copy_stage(
        fl_stage, [_li_row("li/sales/L3/Ops/no-note")], fl_specs)
    fl_reasons = {f.reason for f in fl_stage._flags}
    check("no stop for the flag-only row", fl_refused, [])
    check("row survives", len(fl_survivors), 1)
    check("copy:unfillable_variable flagged", "copy:unfillable_variable" in fl_reasons, True)
    check("copy:approval_unmarked flagged (no Approve: line at all)",
          "copy:approval_unmarked" in fl_reasons, True)
    check("copy:delay_defaulted flagged (no (+N days) label anywhere)",
          "copy:delay_defaulted" in fl_reasons, True)
    check("copy:no_note_request flagged (blank request is the intended no-note shape)",
          "copy:no_note_request" in fl_reasons, True)

    print("\nheyreach: linkedin_approval_gate, direct (WPL3 review fix, 2026-09-17)")

    def _ag_row(name):
        return TabRow(row=1, name=name, campaign_id="", required_vars=(), live="FALSE")

    ag_yes_specs, _ = copy_doc.parse_linkedin_text_lenient(
        _linkedin_copy_section("li/sales/L3/Ops/no-note", messages=["ok body"], approved="yes"))
    ag_changes_specs, _ = copy_doc.parse_linkedin_text_lenient(
        _linkedin_copy_section("li/sales/L3/Ops/note", note="a note",
                              messages=["ok body"], approved="changes"))
    ag_unmarked_specs, _ = copy_doc.parse_linkedin_text_lenient(
        _linkedin_copy_section("li/content/L2/Manager/no-note",
                              messages=["ok body"], approved=None))
    ag_specs = {**ag_yes_specs, **ag_changes_specs, **ag_unmarked_specs}
    ag_rows = [_ag_row("li/sales/L3/Ops/no-note"), _ag_row("li/sales/L3/Ops/note"),
              _ag_row("li/content/L2/Manager/no-note"), _ag_row("li/mentorship/L4/Owner/note")]

    ag_rejected, ag_unmarked = linkedin_approval_gate(ag_rows, ag_specs)
    check("Approve: yes -> not rejected, not unmarked",
          "li/sales/L3/Ops/no-note" in ag_rejected + ag_unmarked, False)
    check("Approve: changes -> rejected, always, gate not confirmed",
          ag_rejected, ["li/sales/L3/Ops/note", "li/mentorship/L4/Owner/note"])
    check("no 'Approve:' line at all -> unmarked, gate not confirmed",
          ag_unmarked, ["li/content/L2/Manager/no-note"])

    ag_rejected2, ag_unmarked2 = linkedin_approval_gate(
        ag_rows, ag_specs, confirm_copy_approved=True)
    check("--confirm-copy-approved empties unmarked", ag_unmarked2, [])
    check("--confirm-copy-approved has ZERO effect on an explicit 'changes' rejection "
          "(the whole point: it only covers the state this repo has no opinion on)",
          ag_rejected2, ["li/sales/L3/Ops/note", "li/mentorship/L4/Owner/note"])
    check("a row with no section at all is always rejected, confirmed or not",
          "li/mentorship/L4/Owner/note" in ag_rejected2, True)

    print("\nheyreach: judge_check, direct")
    hr_probe_specs, hr_probe_errors = copy_doc.parse_linkedin_text_lenient(_wpl3_copy_doc_text())
    check("9 li/ sections parse cleanly from the inline doc (8 core + row 17)",
          (len(hr_probe_specs), hr_probe_errors), (9, {}))
    jc_spec = hr_probe_specs["li/podcast/L4/Owner/no-note"]
    jc_expected = _expected_heyreach_steps(jc_spec)
    jc_blob = json.dumps([[s.delay_after_days, [[v.subject, v.body] for v in s.variants]]
                         for s in jc_expected])
    jc_row = TabRow(row=1, name=jc_spec.name, campaign_id="hr-x", required_vars=(), live="FALSE")
    jc_clean_view = CheckView(id="hr-x", name=jc_spec.name, status="DRAFT", copy_blob=jc_blob,
                              step_count=len(jc_expected), bcc=(), text_only=True,
                              senders=("luka@fake.li",), raw={"status": "DRAFT"},
                              steps=jc_expected)
    check("judge_check: no id -> check:missing_id",
          judge_check(jc_row, "", None, None, provider_name="heyreach")[0], "check:missing_id")
    check("judge_check: id resolves to nothing -> check:missing_id",
          judge_check(jc_row, "hr-x", None, None, provider_name="heyreach")[0], "check:missing_id")
    check("judge_check: shared id -> check:shared_id",
          judge_check(jc_row, "hr-x", jc_clean_view, 5, provider_name="heyreach")[0],
          "check:shared_id")
    misnamed_view = dataclasses.replace(jc_clean_view, name="something-else")
    check("judge_check: live name differs -> check:name_mismatch",
          judge_check(jc_row, "hr-x", misnamed_view, None, provider_name="heyreach")[0],
          "check:name_mismatch")
    empty_view = dataclasses.replace(jc_clean_view, step_count=0)
    check("judge_check: zero steps -> check:incomplete_build",
          judge_check(jc_row, "hr-x", empty_view, None, provider_name="heyreach")[0],
          "check:incomplete_build")
    check("judge_check: a clean, fully-seated campaign passes clean",
          judge_check(jc_row, "hr-x", jc_clean_view, None,
                     provider_name="heyreach", spec=jc_spec), ("", ""))
    failed_view = dataclasses.replace(jc_clean_view, status="FAILED", raw={"status": "FAILED"})
    check("judge_check: FAILED vendor status -> check:campaign_failed",
          judge_check(jc_row, "hr-x", failed_view, None,
                     provider_name="heyreach", spec=jc_spec)[0], "check:campaign_failed")
    noseat_view = dataclasses.replace(jc_clean_view, senders=())
    check("judge_check: no seat -> check:not_configured / no_seat_assigned",
          judge_check(jc_row, "hr-x", noseat_view, None,
                     provider_name="heyreach", spec=jc_spec),
          ("check:not_configured", "no_seat_assigned"))
    jc_row_vars = TabRow(row=1, name=jc_spec.name, campaign_id="hr-x",
                        required_vars=("company_name",), live="FALSE")
    check("judge_check: required var absent from the blob -> check:vars_missing",
          judge_check(jc_row_vars, "hr-x", jc_clean_view, None,
                     provider_name="heyreach", spec=jc_spec)[0], "check:vars_missing")
    reworded_last = jc_expected[:-1] + (dataclasses.replace(
        jc_expected[-1],
        variants=(dataclasses.replace(jc_expected[-1].variants[0],
                                     body="something else entirely"),)),)
    mismatch_view = dataclasses.replace(
        jc_clean_view,
        copy_blob=json.dumps([[s.delay_after_days, [[v.subject, v.body] for v in s.variants]]
                             for s in reworded_last]),
        steps=reworded_last)
    check("judge_check: reworded last step -> check:sequence_mismatch",
          judge_check(jc_row, "hr-x", mismatch_view, None,
                     provider_name="heyreach", spec=jc_spec)[0], "check:sequence_mismatch")

    print("\nheyreach: dedicated-seat rule (decisions.md, 2026-09-17 \"Refinement\"), direct")
    seat_accounts = {
        "luka@fake.li": Account(email="luka@fake.li", from_name="Luka Eric",
                                raw={"id": 1001, "firstName": "Luka", "lastName": "Eric",
                                     "authIsValid": True}),
        "mahan@fake.li": Account(email="mahan@fake.li", from_name="Mahan Khan",
                                 raw={"id": 1002, "firstName": "Mahan", "lastName": "Khan",
                                      "authIsValid": True}),
    }
    check("resolve_seat_name: single connected seat, single-word cell",
          resolve_seat_name("Luka", seat_accounts), ("luka@fake.li", ""))
    check("resolve_seat_name: case-insensitive",
          resolve_seat_name("mahan", seat_accounts), ("mahan@fake.li", ""))
    check("resolve_seat_name: blank cell -> missing, never a crash",
          resolve_seat_name("", seat_accounts), (None, "missing"))
    check("resolve_seat_name: name matches no connected seat -> missing",
          resolve_seat_name("Robin", seat_accounts), (None, "missing"))
    dup_first_accounts = {
        "luka1@fake.li": Account(email="luka1@fake.li",
                                 raw={"id": 1, "firstName": "Luka", "lastName": "A"}),
        "luka2@fake.li": Account(email="luka2@fake.li",
                                 raw={"id": 2, "firstName": "Luka", "lastName": "B"}),
    }
    check("resolve_seat_name: two seats share a first name, one-word cell -> ambiguous",
          resolve_seat_name("Luka", dup_first_accounts), (None, "ambiguous"))
    check("resolve_seat_name: two-word cell disambiguates by last name",
          resolve_seat_name("Luka B", dup_first_accounts), ("luka2@fake.li", ""))

    seat_row = dataclasses.replace(jc_row, live="TRUE", seat="Luka")
    check("judge_check: seat cell names Luka, exactly Luka assigned -> passes",
          judge_check(seat_row, "hr-x", jc_clean_view, None, provider_name="heyreach",
                     spec=jc_spec, heyreach_accounts=seat_accounts), ("", ""))
    both_seats_view = dataclasses.replace(jc_clean_view, senders=("luka@fake.li", "mahan@fake.li"))
    check("judge_check: seat cell names Luka but BOTH seats assigned -> check:seat_mismatch",
          judge_check(seat_row, "hr-x", both_seats_view, None, provider_name="heyreach",
                     spec=jc_spec, heyreach_accounts=seat_accounts)[0], "check:seat_mismatch")
    wrong_seat_view = dataclasses.replace(jc_clean_view, senders=("mahan@fake.li",))
    check("judge_check: seat cell names Luka but Mahan is assigned -> check:seat_mismatch",
          judge_check(seat_row, "hr-x", wrong_seat_view, None, provider_name="heyreach",
                     spec=jc_spec, heyreach_accounts=seat_accounts)[0], "check:seat_mismatch")
    unconnected_seat_row = dataclasses.replace(jc_row, live="TRUE", seat="Robin")
    check("judge_check: seat cell names an unconnected seat -> check:seat_mismatch",
          judge_check(unconnected_seat_row, "hr-x", jc_clean_view, None, provider_name="heyreach",
                     spec=jc_spec, heyreach_accounts=seat_accounts)[0], "check:seat_mismatch")
    check("judge_check: blank seat cell keeps the old readiness-only reading",
          judge_check(jc_row, "hr-x", noseat_view, None,
                     provider_name="heyreach", spec=jc_spec, heyreach_accounts=seat_accounts),
          ("check:not_configured", "no_seat_assigned"))

    print("\nheyreach: table_stage, a live row with a blank seat, direct")
    live_blank_row = TabRow(row=2, name="li/podcast/L4/Owner/no-note", campaign_id="",
                            required_vars=(), live="TRUE", channel="LinkedIn", seat="")
    ts_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("table")
    ts_survivors = table_stage(ts_ledger, [live_blank_row], provider_name="heyreach")
    check("table_stage: a live row with a blank seat stops table:seat_required",
          ts_ledger._stopped[0].reason, "table:seat_required")
    check("table_stage: the row does not survive", ts_survivors, [])
    live_named_row = dataclasses.replace(live_blank_row, seat="Luka")
    ts_ledger2 = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("table")
    ts_survivors2 = table_stage(ts_ledger2, [live_named_row], provider_name="heyreach")
    check("table_stage: a live row WITH a seat survives", len(ts_survivors2), 1)
    not_live_blank_row = dataclasses.replace(live_blank_row, live="FALSE")
    ts_ledger3 = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("table")
    ts_survivors3 = table_stage(ts_ledger3, [not_live_blank_row], provider_name="heyreach")
    check("table_stage: a NOT-live row with a blank seat is fine (not live yet)",
          len(ts_survivors3), 1)

    print("\nheyreach: plan(), an ambiguous seat cell stops the row, direct")
    amb_row = dataclasses.replace(live_named_row, seat="Luka")
    amb_actions = plan([amb_row], {}, {}, provider_name="heyreach",
                       heyreach_accounts=dup_first_accounts)
    check("plan(): a seat cell ambiguous among connected seats stops match:seat_ambiguous",
          amb_actions[0].stop, "match:seat_ambiguous")
    unamb_actions = plan([amb_row], {}, {}, provider_name="heyreach",
                         heyreach_accounts=seat_accounts)
    check("plan(): the same cell against a single-Luka fleet is NOT ambiguous",
          unamb_actions[0].stop, None)

    single_brace_steps = tuple(
        Step(delay_after_days=s.delay_after_days,
            variants=(Variant(body=_to_single_brace(s.variants[0].body)),))
        for s in jc_expected)
    _, sb_normalised = _sequence_mismatch(jc_expected, single_brace_steps)
    check("_sequence_mismatch: a single-brace live body still normalises to a match",
          sb_normalised, True)
    empty_subject_steps = tuple(
        Step(delay_after_days=s.delay_after_days, variants=(Variant(body=s.variants[0].body),))
        for s in jc_expected)
    empty_mismatch, _ = _sequence_mismatch(jc_expected, empty_subject_steps)
    check("_sequence_mismatch: an empty actual subject (WPL1's real shape) is never "
          "treated as a node-kind mismatch",
          empty_mismatch, "")

    print("\nheyreach: WPL3 17-row fixture — dry run covers every bucket")
    hr_fixture = Path(__file__).resolve().parent / "fixtures" / "wpl3-campaigns-tab-linkedin.csv"
    hr_workspace_path = Path(__file__).resolve().parent / "fixtures" / "wpl3-heyreach-workspace.json"
    with open(hr_workspace_path) as f:
        hr_workspace = json.load(f)
    hr_specs, hr_spec_errors = copy_doc.parse_linkedin_text_lenient(_wpl3_copy_doc_text())
    check("9 li/ sections parsed cleanly from the inline doc (8 core + row 17)",
          (len(hr_specs), hr_spec_errors), (9, {}))
    check("row 16 has no section at all (the copy:no_section fixture)",
          "li/sales/L2/Manager/no-note" in hr_specs, False)
    check("row 17's section is present but unapproved",
          hr_specs["li/sales/L2/Manager/note"].approved, False)

    hr_grid = [list(row) for row in read_fixture(hr_fixture)]
    hr_original_b_and_k = [(_cell(row, COL_ID), _cell(row, COL_SMARTLEAD_ID)) for row in hr_grid[1:]]

    def _hr_write(sheet_id, row_number, value, column=ID_COLUMN):
        hr_grid[row_number - 1][COL_HEYREACH_ID] = value

    hr_fake = FakeHeyReach(hr_workspace)

    hr_dry = reconcile(hr_fake, hr_grid, apply=False, sheet_id="fake",
                      write_cell=_hr_write, provider_name="heyreach", specs=hr_specs)
    check("pass 0 (dry): every stage balances", hr_dry.ledger.balanced(), True)
    check("pass 0: exactly one blank separator row (row 10)", hr_dry.blanks, 1)
    check("pass 0: 13 LinkedIn-channel rows arrive, 2 email rows excluded",
          len(hr_dry.rows) - len(hr_dry.excluded_rows), 13)
    check("pass 0: the excluded rows are exactly the two Email-channel rows",
          {e["name"] for e in hr_dry.excluded_rows},
          {"sales/Ops/L3/Head/11-250/owner-reporting",
           "content/Ops/L2/Manager/11-250/content"})

    table_stops = {s.id: s.reason for s in hr_dry.ledger._stages["table"]._stopped}
    check("row 11 (dup of row 3's name): table:duplicate_name",
          table_stops["row11:li/podcast/L4/Owner/note"], "table:duplicate_name")
    check("row 12 (li/badname/...): table:bad_name",
          table_stops["row12:li/badname/L4/Owner/no-note"], "table:bad_name")
    check("row 13 (60+ char persona token): table:name_too_long",
          table_stops["row13:li/podcast/L4/AVeryLongPersonaTokenThatRunsPastFiftyCharsTotal/note"],
          "table:name_too_long")
    check("row 13's assembled name really is over the 50-char cap",
          len("li/podcast/L4/AVeryLongPersonaTokenThatRunsPastFiftyCharsTotal/note")
          > HEYREACH_NAME_MAX, True)

    copy_stops = {a.row.ledger_id: a.stop for a in hr_dry.actions if a.stop and a.stop.startswith("copy:")}
    check("row 16 (no section in the doc): copy:no_section",
          copy_stops["row16:li/sales/L2/Manager/no-note"], "copy:no_section")
    check("row 17 (Approve: changes): copy:not_approved",
          copy_stops["row17:li/sales/L2/Manager/note"], "copy:not_approved")

    hr_dry_actions = {a.row.name: a for a in hr_dry.actions}
    check("row 2 (M blank, no matching campaign): create",
          hr_dry_actions["li/podcast/L4/Owner/no-note"].action, "create")
    check("row 3 (M=hr-unchanged, exact name + sequence + seats): unchanged",
          hr_dry_actions["li/podcast/L4/Owner/note"].action, "unchanged")
    check("row 4 (M=hr-rename, live campaign carries the old name): rename",
          hr_dry_actions["li/mentorship/L4/Owner/no-note"].action, "rename")
    check("row 5 (M blank, exact-name campaign exists elsewhere): adopt",
          hr_dry_actions["li/mentorship/L4/Owner/note"].action, "adopt")
    check("row 5's adopt is flagged match:adopted_by_name",
          hr_dry_actions["li/mentorship/L4/Owner/note"].flag, "match:adopted_by_name")
    check("row 6 (M=hr-missing, live FALSE): match:id_not_found",
          hr_dry_actions["li/sales/L3/Ops/no-note"].stop, "match:id_not_found")
    check("row 7 (M blank, two same-named live campaigns): match:ambiguous_name",
          hr_dry_actions["li/sales/L3/Ops/note"].stop, "match:ambiguous_name")
    check("row 8 (M=hr-seq-drift, exact name): unchanged (the drift shows up at check)",
          hr_dry_actions["li/content/L2/Manager/no-note"].action, "unchanged")
    check("row 9 (M=hr-no-seats, exact name): unchanged (the empty seat list shows up at check)",
          hr_dry_actions["li/content/L2/Manager/note"].action, "unchanged")

    hr_dry_checks = {c["name"]: c for c in hr_dry.checks}
    check("row 3: full pass, name + sequence + seats all already correct",
          hr_dry_checks["li/podcast/L4/Owner/note"]["reason"], "")
    check("row 8: check:sequence_mismatch (message 2 reworded on the live campaign)",
          hr_dry_checks["li/content/L2/Manager/no-note"]["reason"], "check:sequence_mismatch")
    check("row 9: check:not_configured (campaignAccountIds is empty)",
          hr_dry_checks["li/content/L2/Manager/note"]["reason"], "check:not_configured")

    check("row 14 (Email channel, real Smartlead id): excluded from the heyreach run",
          "sales/Ops/L3/Head/11-250/owner-reporting" in hr_dry_actions, False)
    check("row 15 (channel blank -> defaults Email): excluded from the heyreach run",
          "content/Ops/L2/Manager/11-250/content" in hr_dry_actions, False)

    # Dry run: `tab_ids` is built from `effective_id` (the TAB CELL), never
    # `Action.campaign_id` — until an apply actually writes an id back, a
    # row that only RESOLVED to a campaign (row 5's adopt target, row 7's
    # two ambiguous look-alikes) still reads as "the tab doesn't know this
    # id" here too. hr-orphan is the one campaign no row will EVER resolve
    # to, dry or applied — that is the fact this assertion actually proves.
    check("orphans: hr-orphan (li/sales/L4/Owner/note, in no tab row)",
          "hr-orphan" in {o["id"] for o in hr_dry.orphans}, True)
    check("orphans: 'Solar Outreach | LinkedIn | MJ' is ignored, never an orphan",
          any(o["id"] == "solar-mj" for o in hr_dry.orphans), False)
    check("ignored count includes the Solar campaign", hr_dry.ignored >= 1, True)

    # WPL3 review fix (2026-09-17): the run report's `bad_rows` used to be
    # `len(run.rows) - len(run.actions)`, which folds the 2 channel-excluded
    # Email rows into "bad" even though they're healthy rows for a
    # different channel, already reported separately as
    # `extra["excluded_rows"]`. The corrected formula subtracts them:
    # `len(run.rows) - len(run.excluded_rows) - len(run.actions)` — for
    # this fixture that isolates exactly the 3 real table-stage failures
    # (row 11 duplicate, row 12 bad name, row 13 name too long), never the
    # 2 excluded rows.
    check("bad_rows (old, buggy formula) wrongly counts the 2 excluded rows as bad",
          len(hr_dry.rows) - len(hr_dry.actions), 5)
    check("bad_rows (corrected formula) counts only the 3 real table-stage failures",
          len(hr_dry.rows) - len(hr_dry.excluded_rows) - len(hr_dry.actions), 3)

    print("\nheyreach: same fixture, --apply — the 6 survivors reach clean, "
          "idempotent on a second run")
    hr_apply1 = reconcile(hr_fake, hr_grid, apply=True, sheet_id="fake",
                         write_cell=_hr_write, provider_name="heyreach", specs=hr_specs)
    check("pass 1 (apply): every stage balances", hr_apply1.ledger.balanced(), True)
    hr_apply1_actions = {a.row.name: a for a in hr_apply1.actions}
    check("pass 1: exactly the one fresh row created",
          sorted(n for n, a in hr_apply1_actions.items() if a.action == "create"),
          ["li/podcast/L4/Owner/no-note"])
    create_calls = [c for c in hr_fake.calls if c[0] == "create_campaign"]
    check("pass 1: exactly 1 create_campaign call", len(create_calls), 1)
    check("pass 1: rename_campaign called for the row-4 repair",
          any(c[0] == "rename_campaign" and c[1] == "hr-rename" for c in hr_fake.calls), True)
    check("pass 1: set_sequence called for the row-8 repair (reworded message)",
          any(c[0] == "set_sequence" and c[1] == "hr-seq-drift" for c in hr_fake.calls), True)
    check("pass 1: no set_sequence call for the already-clean row 3",
          any(c[0] == "set_sequence" and c[1] == "hr-unchanged" for c in hr_fake.calls), False)
    check("pass 1: assign_accounts called for the row-9 repair (no seats)",
          any(c[0] == "assign_accounts" and c[1] == "hr-no-seats" for c in hr_fake.calls), True)
    check("pass 1: assign_accounts NOT called for the already-seated row 3",
          any(c[0] == "assign_accounts" and c[1] == "hr-unchanged" for c in hr_fake.calls), False)
    check("pass 1: row 5's id (hr-adopt-target) landed on the grid (column M)",
          hr_grid[hr_dry_actions["li/mentorship/L4/Owner/note"].row.row - 1][COL_HEYREACH_ID],
          "hr-adopt-target")
    hr_apply1_checks = {c["name"]: c for c in hr_apply1.checks}
    for n in ("li/podcast/L4/Owner/no-note", "li/podcast/L4/Owner/note",
             "li/mentorship/L4/Owner/no-note", "li/mentorship/L4/Owner/note",
             "li/content/L2/Manager/no-note", "li/content/L2/Manager/note"):
        check(f"pass 1: {n} now passes clean", hr_apply1_checks[n]["reason"], "")
    check("pass 1: no write ever touched column K or B (untouched vs. the original grid)",
          [(_cell(row, COL_ID), _cell(row, COL_SMARTLEAD_ID)) for row in hr_grid[1:]],
          hr_original_b_and_k)
    check("pass 1: hr-adopt-target is no longer an orphan (row 5's id is now on the tab)",
          "hr-adopt-target" in {o["id"] for o in hr_apply1.orphans}, False)
    check("pass 1: hr-dup-a/hr-dup-b stay orphans forever (row 7 never resolves to either)",
          {"hr-dup-a", "hr-dup-b"} <= {o["id"] for o in hr_apply1.orphans}, True)
    check("pass 1: hr-orphan is still an orphan after the apply too",
          "hr-orphan" in {o["id"] for o in hr_apply1.orphans}, True)

    calls_before_apply2 = len(hr_fake.calls)
    hr_apply2 = reconcile(hr_fake, hr_grid, apply=True, sheet_id="fake",
                         write_cell=_hr_write, provider_name="heyreach", specs=hr_specs)
    check("pass 2 (idempotent re-run): every stage balances", hr_apply2.ledger.balanced(), True)
    six_survivors = {"li/podcast/L4/Owner/no-note", "li/podcast/L4/Owner/note",
                    "li/mentorship/L4/Owner/no-note", "li/mentorship/L4/Owner/note",
                    "li/content/L2/Manager/no-note", "li/content/L2/Manager/note"}
    check("pass 2: every one of the 6 survivors now reads unchanged",
          {a.action for a in hr_apply2.actions if a.row.name in six_survivors}, {"unchanged"})
    pass2_calls = hr_fake.calls[calls_before_apply2:]
    check("pass 2: zero create_campaign calls", [c for c in pass2_calls if c[0] == "create_campaign"], [])
    check("pass 2: zero rename_campaign calls", [c for c in pass2_calls if c[0] == "rename_campaign"], [])
    check("pass 2: zero set_sequence calls", [c for c in pass2_calls if c[0] == "set_sequence"], [])
    check("pass 2: zero assign_accounts calls", [c for c in pass2_calls if c[0] == "assign_accounts"], [])

    print("\nheyreach: apply:no_seats (seats=())")
    hr_noseat_before = [list(r) for r in read_fixture(hr_fixture)]
    hr_noseat_grid = [list(row) for row in hr_noseat_before]
    hr_noseat_fake = FakeHeyReach(hr_workspace, seats=())
    hr_noseat_run = reconcile(hr_noseat_fake, hr_noseat_grid, apply=True, sheet_id="fake",
                             write_cell=lambda *a, **k: None,
                             provider_name="heyreach", specs=hr_specs)
    apply_stops = hr_noseat_run.ledger._stages["apply"]._stopped
    # WPL3 "Refinement" (2026-09-17): with 0 connected seats, a row that
    # NAMES one (the 3 live rows, column N = Luka/Luka/Mahan) stops
    # `apply:seat_missing` — a specific, per-row fact — while a row with a
    # blank seat cell (the 3 not-yet-live survivors) still gets the older,
    # generic `apply:no_seats` this test used to assert for all 6.
    check("apply:no_seats/seat_missing: reasons split by whether the row names a seat",
          {s.reason for s in apply_stops}, {"apply:no_seats", "apply:seat_missing"})
    check("apply:seat_missing: exactly the 3 named-seat rows",
          {s.id for s in apply_stops if s.reason == "apply:seat_missing"},
          {"row2:li/podcast/L4/Owner/no-note", "row4:li/mentorship/L4/Owner/no-note",
           "row8:li/content/L2/Manager/no-note"})
    check("apply:no_seats: exactly the 3 blank-seat-cell survivors",
          {s.id for s in apply_stops if s.reason == "apply:no_seats"},
          {"row3:li/podcast/L4/Owner/note", "row5:li/mentorship/L4/Owner/note",
           "row9:li/content/L2/Manager/note"})
    check("apply:no_seats/seat_missing: all 6 create/rename/adopt/unchanged rows stopped",
          len(apply_stops), 6)
    check("apply:no_seats/seat_missing: zero create_campaign calls",
          [c for c in hr_noseat_fake.calls if c[0] == "create_campaign"], [])
    check("apply:no_seats/seat_missing: the grid is untouched", hr_noseat_grid, hr_noseat_before)

    print("\nheyreach: apply:seat_missing — some seats connected, but not the named one")
    hr_partial_grid = [list(row) for row in read_fixture(hr_fixture)]
    hr_partial_fake = FakeHeyReach(hr_workspace, seats=("mahan@fake.li",))
    hr_partial_run = reconcile(hr_partial_fake, hr_partial_grid, apply=True, sheet_id="fake",
                              write_cell=lambda *a, **k: None,
                              provider_name="heyreach", specs=hr_specs)
    partial_stops = {s.id: s.reason for s in hr_partial_run.ledger._stages["apply"]._stopped}
    check("only Mahan connected: the two Luka-named live rows refused apply:seat_missing",
          {partial_stops.get("row2:li/podcast/L4/Owner/no-note"),
           partial_stops.get("row4:li/mentorship/L4/Owner/no-note")},
          {"apply:seat_missing"})
    check("only Mahan connected: the Mahan-named live row is NOT in the stop list "
          "(its seat IS connected)",
          "row8:li/content/L2/Manager/no-note" in partial_stops, False)
    check("only Mahan connected: content/no-note's campaign got exactly Mahan assigned",
          any(c[0] == "assign_accounts" and c[1] == "hr-seq-drift"
              and c[2] == ["mahan@fake.li"] for c in hr_partial_fake.calls), True)

    print("\nheyreach: correct single-seat assignment for each of the 3 live rows "
          "(default two-seat fake, both connected)")
    check("podcast/no-note (create): create_campaign got exactly [Luka] as account_ids",
          [c[2].get("account_ids") for c in hr_fake.calls
           if c[0] == "create_campaign" and c[1] == "li/podcast/L4/Owner/no-note"],
          [["luka@fake.li"]])
    check("mentorship/no-note (rename hr-rename, was both seats): reassigned to exactly Luka",
          any(c[0] == "assign_accounts" and c[1] == "hr-rename" and c[2] == ["luka@fake.li"]
              for c in hr_fake.calls), True)
    check("content/no-note (unchanged hr-seq-drift, was both seats): reassigned to exactly Mahan",
          any(c[0] == "assign_accounts" and c[1] == "hr-seq-drift" and c[2] == ["mahan@fake.li"]
              for c in hr_fake.calls), True)
    hr_seated = {c.id: c for c in hr_fake._campaigns.values()}
    check("hr-rename now carries exactly Luka, not Mahan too",
          hr_seated["hr-rename"].senders, ("luka@fake.li",))
    check("hr-seq-drift now carries exactly Mahan, not Luka too",
          hr_seated["hr-seq-drift"].senders, ("mahan@fake.li",))

    print("\nheyreach: --heyreach-seats/HEYREACH_SEAT_IDS override, direct "
          "(WPL3 review fix, 2026-09-17)")
    check("resolved_heyreach_seat_ids: CLI value wins, comma-split, trimmed",
          resolved_heyreach_seat_ids(" 210622 , 999001 "), ("210622", "999001"))
    check("resolved_heyreach_seat_ids: no CLI value, no env -> ()",
          resolved_heyreach_seat_ids(None), ())
    os.environ["HEYREACH_SEAT_IDS"] = "210622,999001"
    try:
        check("resolved_heyreach_seat_ids: falls back to $HEYREACH_SEAT_IDS",
              resolved_heyreach_seat_ids(None), ("210622", "999001"))
        check("resolved_heyreach_seat_ids: an explicit '' CLI value does not "
              "fall through to the env var",
              resolved_heyreach_seat_ids(""), ())
    finally:
        del os.environ["HEYREACH_SEAT_IDS"]

    hr_override_grid = [list(row) for row in read_fixture(hr_fixture)]
    hr_override_fake = FakeHeyReach(hr_workspace, seats=())
    hr_override_run = reconcile(hr_override_fake, hr_override_grid, apply=True, sheet_id="fake",
                               write_cell=lambda *a, **k: None,
                               provider_name="heyreach", specs=hr_specs,
                               heyreach_seat_ids=("210622", "999001"))
    check("--heyreach-seats override: apply balances with 0 live seats",
          hr_override_run.ledger.balanced(), True)
    check("--heyreach-seats override: zero apply:no_seats stops",
          [s for s in hr_override_run.ledger._stages["apply"]._stopped
           if s.reason == "apply:no_seats"], [])
    override_creates = [c for c in hr_override_fake.calls if c[0] == "create_campaign"]
    check("--heyreach-seats override: the one fresh row still gets created",
          len(override_creates), 1)
    check("--heyreach-seats override: create_campaign carries the override "
          "seat ids as account_ids (the field the live API 400s without)",
          override_creates[0][2].get("account_ids"), ["210622", "999001"])

    print("\nheyreach: token-normalisation flag (single_brace=True)")
    hr_sb_fake = FakeHeyReach(hr_workspace, single_brace=True)
    hr_sb_grid = [list(row) for row in read_fixture(hr_fixture)]
    hr_sb_dry = reconcile(hr_sb_fake, hr_sb_grid, apply=False,
                         write_cell=lambda *a, **k: None, provider_name="heyreach",
                         specs=hr_specs)
    sb_checks = {c["name"]: c for c in hr_sb_dry.checks}
    check("single_brace=True: a byte-for-byte-elsewhere-clean campaign still passes",
          sb_checks["li/podcast/L4/Owner/note"]["reason"], "")
    sb_normalised_flags = [f for f in hr_sb_dry.ledger._stages["check"]._flags
                           if f.reason == "check:token_syntax_normalised"]
    check("single_brace=True: at least one row flagged check:token_syntax_normalised",
          len(sb_normalised_flags) > 0, True)

    print("\nheyreach: apply:api_error and apply:sheet_write_failed, direct")
    hr_err_fake = FakeHeyReach(hr_workspace, fail_create="li/podcast/L4/Owner/no-note")
    hr_err_grid = [list(row) for row in read_fixture(hr_fixture)]
    hr_err_run = reconcile(hr_err_fake, hr_err_grid, apply=True, sheet_id="fake",
                          write_cell=lambda *a, **k: None, provider_name="heyreach",
                          specs=hr_specs)
    hr_err_by_row = {s.id: s for s in hr_err_run.ledger._stages["apply"]._stopped}
    check("a raising create_campaign -> apply:api_error",
          any(s.reason == "apply:api_error" for s in hr_err_by_row.values()), True)

    def _boom_write(*a, **k):
        raise RuntimeError("sheet is down")

    hr_wf_fake = FakeHeyReach(hr_workspace)
    hr_wf_grid = [list(row) for row in read_fixture(hr_fixture)]
    hr_wf_run = reconcile(hr_wf_fake, hr_wf_grid, apply=True, sheet_id="fake",
                         write_cell=_boom_write, provider_name="heyreach", specs=hr_specs)
    check("a raising write_cell -> apply:sheet_write_failed",
          any(s.reason == "apply:sheet_write_failed"
              for s in hr_wf_run.ledger._stages["apply"]._stopped),
          True)

    print("\nheyreach: orphans, direct (isolated from the tab entirely)")
    orphan_campaigns = [Campaign(id="stray-1", name="li/orphan/L2/Manager/no-note",
                                status="draft", raw={"status": "DRAFT"})]
    orphan_views = [view_from_heyreach(c) for c in orphan_campaigns]
    orphan_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    hr_orphans, hr_ignored = orphans_stage(orphan_ledger.stage("orphans"), orphan_views, set())
    check("a stray li/ campaign not in the tab is reported as an orphan",
          [o["id"] for o in hr_orphans], ["stray-1"])

    return ok


# ───────────────────────────────────────────────────────────────────── cli

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog=TOOL, description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--apply", action="store_true",
                   help="rename, create and write ids back (default: dry run)")
    p.add_argument("--selftest", action="store_true", help="fixtures only, no network")
    p.add_argument("--label", default="campaign-reconcile",
                   help="run report is <date>-campaign-reconcile[-<label>][-apply].json")
    p.add_argument("--sheet", default=SHEET_ID, help="spreadsheet id (default: Outreach Planner)")
    p.add_argument("--provider", choices=("instantly", "smartlead", "heyreach"),
                   default=resolved_provider_name(),
                   help="sending provider (default: SENDING_PROVIDER, else instantly)")
    p.add_argument("--copy-doc", default=None,
                   help="the copy doc campaigns are built from (default: "
                        f"{copy_doc.COPY_DOC} for instantly/smartlead, "
                        f"{copy_doc.LINKEDIN_COPY_DOC} for heyreach)")
    p.add_argument("--variant-policy", choices=("all", "first-only", "refuse"), default="all",
                   help="smartlead only, ignored on --provider heyreach (a HeyReach step "
                        "carries exactly one variant, never truncated): write every "
                        "variant of a multi-variant step (default — decisions.md "
                        "2026-09-15 23:40: copy stays verbatim), keep variant 1 and flag "
                        "the rest as dropped, or refuse the row at the copy stage (kept "
                        "for history)")
    p.add_argument("--content-copy", choices=("doc", "placeholder"), default="doc",
                   help="smartlead only, ignored on --provider heyreach: use the doc's "
                        "content-lane copy as written (default), or force the COPY "
                        "PENDING placeholder regardless")
    p.add_argument("--rename-b-header", action="store_true",
                   help="with --apply on smartlead: rename column B1 to 'instantly_id' "
                        "(default: off; every run prints the current header instead)")
    p.add_argument("--routing-only", action="store_true",
                   help="exit code reflects only the ROUTING verdict (35 tab rows = "
                        "35 correctly named campaigns with matching copy) — a bare "
                        "check:not_configured never fails it. For the e2e test; the "
                        "default exit code still reflects the CONFIGURED verdict")
    p.add_argument("--heyreach-seats", default=None,
                   help="heyreach --apply only: comma-separated seat ids to use when "
                        "li_account/GetAll reports 0 connected seats despite a real "
                        "one existing (falls back to $HEYREACH_SEAT_IDS; this tool "
                        "picks no seat id of its own — supply the ones you have "
                        "confirmed connected in the HeyReach UI)")
    p.add_argument("--confirm-copy-approved", action="store_true",
                   help="heyreach --apply only: the repo copy doc carries no "
                        "'Approve: yes' line by design (decisions.md 2026-09-16 "
                        "18:16 — approval happens in the companion Google Doc); "
                        "pass this once you have checked every campaign's approval "
                        "there. Never bypasses a section explicitly marked "
                        "'Approve: changes' or a row with no section at all — "
                        "those still refuse the run unconditionally")
    args = p.parse_args(argv)

    if args.selftest:
        ok = selftest()
        print("\nSELFTEST " + ("PASSED" if ok else "FAILED"))
        return 0 if ok else 1

    provider_name = args.provider
    specs: dict = {}
    copy_doc_errors: dict[str, str] = {}
    if args.copy_doc is None:
        args.copy_doc = copy_doc.LINKEDIN_COPY_DOC if provider_name == "heyreach" \
            else copy_doc.COPY_DOC

    if provider_name == "heyreach":
        try:
            # Lazy, deliberately: WPL1 (`heyreach.py`) is a sibling
            # package's file. `--selftest` above never reaches this branch
            # at all, so the selftest never depends on it either.
            from . import heyreach
        except ImportError:
            print("tools/ingest/heyreach.py is not built yet (WPL1)", file=sys.stderr)
            return 2
        provider = heyreach.HeyReachProvider(dry_run=not args.apply)
        if not provider.api_key:
            print("HEYREACH_API_KEY not set (set -a && . ./.env && set +a)", file=sys.stderr)
            return 2
        try:
            specs, copy_doc_errors = copy_doc.parse_linkedin_lenient(args.copy_doc)
        except OSError as e:
            print(f"could not read the copy doc {args.copy_doc}: {e}", file=sys.stderr)
            return 2
        except copy_doc.CopyDocError as e:
            print(f"could not parse the copy doc {args.copy_doc}: {e}", file=sys.stderr)
            return 2
        for name, err in copy_doc_errors.items():
            print(f"linkedin copy doc section {name!r} is malformed; that row will be "
                  f"refused as copy:malformed_section: {err}", file=sys.stderr)
    elif provider_name == "smartlead":
        provider = smartlead.SmartleadProvider(dry_run=not args.apply)
        if not provider.api_key:
            print("SMARTLEAD_API_KEY not set (set -a && . ./.env && set +a)", file=sys.stderr)
            return 2
        try:
            # `parse_lenient`, not `parse`: one malformed `### ` section
            # must refuse exactly that campaign, never all 35 (WP12 review,
            # 2026-09-15). Only a genuinely doc-wide failure — the file is
            # unreadable, or a heading has no name at all — is fatal here;
            # everything else becomes a per-row `copy:malformed_section`
            # stop inside `copy_stage`, with a report still written.
            specs, copy_doc_errors = copy_doc.parse_lenient(args.copy_doc)
        except OSError as e:
            print(f"could not read the copy doc {args.copy_doc}: {e}", file=sys.stderr)
            return 2
        except copy_doc.CopyDocError as e:
            print(f"could not parse the copy doc {args.copy_doc}: {e}", file=sys.stderr)
            return 2
        for name, err in copy_doc_errors.items():
            print(f"copy doc section {name!r} is malformed; that row will be "
                  f"refused as copy:malformed_section: {err}", file=sys.stderr)
    else:
        # This branch is Instantly-only by design (10-smartlead-migration.md
        # §1.6): it works on raw Instantly dicts (build_create_body,
        # judge_check via view_from_instantly, _canonical_sequences), so it
        # constructs InstantlyProvider directly rather than going through
        # provider.get(), which could hand back a different vendor's client.
        provider = InstantlyProvider(dry_run=not args.apply)
        if not provider.api_key:
            print("INSTANTLY_API_KEY not set (set -a && . ./.env && set +a)", file=sys.stderr)
            return 2

    started = now_iso()
    try:
        grid = read_tab(args.sheet)
    except (RuntimeError, ValueError) as e:
        print(f"could not read the Campaigns tab: {e}", file=sys.stderr)
        return 2

    b1 = grid[0][COL_ID] if len(grid[0]) > COL_ID else ""
    print(f"column B1 (instantly id header) is currently {b1!r}", file=sys.stderr)
    if args.rename_b_header and args.apply and b1 != INSTANTLY_ID_HEADER:
        write_id_cell(args.sheet, 1, INSTANTLY_ID_HEADER, column=ID_COLUMN)
        print(f"renamed column B1 to {INSTANTLY_ID_HEADER!r}", file=sys.stderr)

    if provider_name == "smartlead":
        k1 = grid[0][COL_SMARTLEAD_ID] if len(grid[0]) > COL_SMARTLEAD_ID else ""
        if args.apply:
            refusal = refuse_unknown_k1(k1)
            if refusal:
                print(refusal, file=sys.stderr)
                return 2
            if k1 != SMARTLEAD_ID_HEADER:
                write_id_cell(args.sheet, 1, SMARTLEAD_ID_HEADER, column=SMARTLEAD_ID_COLUMN)
                print(f"wrote {SMARTLEAD_ID_HEADER!r} into column {SMARTLEAD_ID_COLUMN}1",
                      file=sys.stderr)

    if provider_name == "heyreach":
        m1 = grid[0][COL_HEYREACH_ID] if len(grid[0]) > COL_HEYREACH_ID else ""
        if args.apply:
            refusal = refuse_unknown_m1(m1)
            if refusal:
                print(refusal, file=sys.stderr)
                return 2
            if m1 != HEYREACH_ID_HEADER:
                write_id_cell(args.sheet, 1, HEYREACH_ID_HEADER, column=HEYREACH_ID_COLUMN)
                print(f"wrote {HEYREACH_ID_HEADER!r} into column {HEYREACH_ID_COLUMN}1",
                      file=sys.stderr)

        if args.apply:
            # The approval gate. Decisions.md (2026-09-16 18:16) makes
            # creating these 8 campaigns conditional on Luka approving the
            # copy; there is no flag anywhere in this design that skips it.
            # Computed over the exact rows that would actually reach
            # `match` this run — channel-filtered, table-stage-survived —
            # so a row this run would never touch can't block one it would.
            #
            # Two genuinely different states hide behind `spec.approved is
            # not True`, and this gate used to refuse both identically
            # (WPL3 review fix, 2026-09-17):
            #   - `approved is False` — a section marked `Approve: changes`
            #     (or missing entirely). A real rejection signal. Always
            #     refuses; no flag anywhere skips this one.
            #   - `approved is None` — no `Approve:` line in THIS file.
            #     The strategy doc this tool reads by default
            #     (`copy_doc.LINKEDIN_COPY_DOC`) says outright that the
            #     marker lives in "the companion Google Doc", and
            #     decisions.md 2026-09-16 18:16 puts the real approval
            #     there too ("Luka approves all eight in one Google Doc").
            #     That doc is outside this package's reach (no Google
            #     Docs integration in scope here), so this state can
            #     NEVER self-clear no matter how many times the real
            #     approval happens — the gate would refuse forever. This
            #     tool still refuses it by default (never a silent
            #     bypass), but `--confirm-copy-approved` lets the operator
            #     who has actually checked the Google Doc say so
            #     explicitly; it does nothing at all for a row that is
            #     REJECTED (`approved is False`) — only for one this repo
            #     simply has no opinion on yet.
            gate_rows, _ = tab_rows(grid, id_index=id_index(provider_name))
            gate_rows, _ = select_channel(gate_rows, channel_for(provider_name))
            gate_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
            gate_survivors = table_stage(gate_ledger.stage("table"), gate_rows,
                                        provider_name=provider_name)
            rejected, unmarked = linkedin_approval_gate(
                gate_survivors, specs, confirm_copy_approved=args.confirm_copy_approved)
            if rejected or unmarked:
                print("refusing --apply:", file=sys.stderr)
                if rejected:
                    print("  marked 'Approve: changes' (or missing a section "
                          "entirely) in the copy doc:", file=sys.stderr)
                    for name in rejected:
                        print(f"    {name}", file=sys.stderr)
                if unmarked:
                    print("  carry no 'Approve: yes' line in "
                          f"{args.copy_doc or copy_doc.LINKEDIN_COPY_DOC} — approval for "
                          "this batch lives in the companion Google Doc "
                          "(decisions.md 2026-09-16 18:16); re-run with "
                          "--confirm-copy-approved once you've checked it there:",
                          file=sys.stderr)
                    for name in unmarked:
                        print(f"    {name}", file=sys.stderr)
                return 2

    run = reconcile(provider, grid, apply=args.apply, sheet_id=args.sheet,
                    log=lambda m: print(m, file=sys.stderr),
                    provider_name=provider_name, specs=specs,
                    variant_policy=args.variant_policy, content_copy=args.content_copy,
                    copy_doc_errors=copy_doc_errors,
                    heyreach_seat_ids=resolved_heyreach_seat_ids(args.heyreach_seats))

    _print_run(run.actions, run.checks, run.orphans, run.ignored)
    print("\n" + run.ledger.render())

    verdict = routing_verdict(run.checks)
    extra = {
        "provider": provider_name,
        "id_column": id_column(provider_name),
        "sheet": {"id": args.sheet, "tab": TAB, "rows": len(run.rows),
                  "blank_rows": run.blanks,
                  # `run.rows` is every non-blank row BEFORE the channel
                  # filter (`reconcile`'s own docstring); `run.excluded_rows`
                  # is the other-channel pile that filter set aside — a
                  # healthy Email row on a heyreach run, or vice versa.
                  # Subtracting it here used to be missing (WPL3 review fix,
                  # 2026-09-17), so a --provider heyreach run against the
                  # 35-row mixed-channel tab reported ~22 "bad" rows that
                  # were never bad at all, just the wrong channel — already
                  # reported, correctly, in `extra["excluded_rows"]` below.
                  "bad_rows": len(run.rows) - len(run.excluded_rows) - len(run.actions)},
        # `tab_id` is what the id column holds (after an apply, what it now
        # holds); `resolved_id` is the campaign this row already IS — null on
        # a create, even when the tab still carries a shared id it is losing.
        "plan": [{"row": a.row.row, "name": a.row.name, "action": a.action,
                  "tab_id": a.effective_id or None, "resolved_id": a.campaign_id,
                  "current_name": a.current_name, "instantly_id": a.row.instantly_id,
                  "source_row": a.source_row, "source_id": a.source_id,
                  "source_why": a.source_why, "stop": a.stop, "detail": a.detail,
                  "live": a.row.live, "required_vars": list(a.row.required_vars)}
                 for a in run.actions],
        "copy": [{"row": a.row.row, "name": a.row.name, "stop": a.stop, "detail": a.detail}
                 for a in run.actions if a.stop and a.stop.startswith("copy:")],
        "incomplete": run.incomplete,
        "check": run.checks,
        "orphans": run.orphans,
        "ignored_campaigns": run.ignored,
        "channel": channel_for(provider_name),
        "excluded_rows": run.excluded_rows,
        "seats": {"ids": list(run.seats), "count": len(run.seats)},
        # Two verdicts, not one (2026-09-16) — see `routing_verdict`'s
        # docstring. `routing` is "35 tab rows = 35 correctly named
        # campaigns with matching copy"; `configured` additionally
        # requires senders/BCC/plain text and is the harder bar
        # `run.failed_checks` always used.
        "routing": verdict["routing"],
        "configured": verdict["configured"],
    }
    path, report = write_report(tool=TOOL, label=run_label(args.label, args.apply),
                                ledger=run.ledger, started=started, ended=now_iso(),
                                applied=args.apply, extra=extra,
                                directory=runs_dir("ingest"))
    print(f"\nwrote {path}", file=sys.stderr)

    routing, configured = verdict["routing"], verdict["configured"]
    if routing["passed"] == routing["total"]:
        print(f"\nROUTING TEST PASSED: {routing['total']} of {routing['total']} tab rows "
              f"are one correctly named campaign", file=sys.stderr)
    else:
        routing_reasons = ", ".join(f"{r} ({n})" for r, n in sorted(routing["reasons"].items()))
        print(f"\nROUTING TEST FAILED: {routing['total'] - routing['passed']} of "
              f"{routing['total']} tab rows are not one correctly named campaign "
              f"({routing_reasons})", file=sys.stderr)
    configured_reasons = ", ".join(f"{r} ({n})" for r, n in sorted(configured["reasons"].items()))
    print(f"configured: {configured['passed']} of {configured['total']} rows"
          + (f" ({configured_reasons})" if configured_reasons else ""), file=sys.stderr)
    if not report["balanced"]:
        print("\nLEDGER DID NOT BALANCE", file=sys.stderr)
    return verdict_exit_code(verdict, routing_only=args.routing_only,
                             balanced=report["balanced"])


if __name__ == "__main__":
    sys.exit(main())
