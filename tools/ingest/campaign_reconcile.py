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

**Columns are found by header text, never by position** (2026-09-30, the
Status change): every read resolves each column from the tab's header row
(`resolve_layout`: lowercase, trimmed, spaces/underscores/hyphens equal),
and a missing required header raises `TabHeaderError` before anything is
read or written. Each id write-back re-reads the tab first and finds its
row by name and its column by header (`locate_row`), so a human sorting the
tab or moving a column between the read and the write can never point a
write at the wrong cell. The
layout on 2026-09-30 is `CURRENT_HEADER`: A name, B Status, C Instantly id,
... J required vars, K Smartlead id, L channel, M LinkedIn id.
`id_column`/`id_index` pick the provider's id column (Instantly id on
`instantly`, Smartlead id on `smartlead`), from a given header or from
`CURRENT_HEADER`. The Instantly id column is frozen and NEVER written by the
Smartlead path.

**Status** (column `Status`: Live / Planning / Archived, `normalise_status`)
is a human decision and no tool writes it. Live and Planning rows are
reconciled alike (so flipping a row to Live needs no further setup); an
Archived row stops at `table` (`table:archived`) before any stage that can
write, is never created, adopted, renamed, configured or checked, and its
campaign id is never reported as an orphan. A blank or unknown status reads
as Planning and is flagged `table:status_defaulted`. Flipping a row to Live
stays a human act after `preflight.py` passes (`06-instantly-dispatch.md`,
node 1).

**LinkedIn rows are not this tool's.** A row whose column L `channel` is
`LinkedIn` belongs to the LinkedIn engine (Unipile + Convex, `tools/linkedin/`,
provider `unipile`); every run here excludes it before the `table` stage
(`select_channel`) and never reads or writes its column M id. HeyReach
retired 2026-09-24 (decisions.md 2026-09-24 17:26), and this tool's
`--provider heyreach` mode went with it.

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
from .provider import Campaign, Step, Variant, resolved_name as resolved_provider_name
from .report import now_iso, runs_dir, write_report
from . import copy_doc
from . import smartlead
from .smartlead import SmartleadCreateIncomplete, SmartleadRenameUnsupported

TOOL = "campaign_reconcile"

# ─────────────────────────────────────────────────────────────── the tab

SHEET_ID = "1kQGmoW1n1RA4n_nzf9867MzVTI272-hhx_TMU48no90"
TAB = "Campaigns"
TAB_RANGE = f"'{TAB}'!A1:Z200"          # generous width: columns are found by header
GSHEETS = os.path.expanduser("~/bin/gsheets")

# The header row as read live on 2026-09-30 evening: Luka replaced the
# TRUE/FALSE `live` column J with `Status` at B, then an `Approach` column
# went in at C the same day, so the Instantly id sits in D and the Smartlead
# id in L. Columns move; that is why nothing reads a cell by these
# positions: every read resolves its columns from the tab's OWN header row
# (`resolve_layout`). This tuple only supplies the defaults for callers
# that ask for a column without a header in hand (`id_index`/`id_column`
# with no `header=`), and the layout the selftest builds its grids in.
CURRENT_HEADER = ("name", "Status", "Approach", "Instantly id", "niche", "sub-niche",
                  "target_level", "persona", "Employee_range", "use-case", "required vars",
                  "Smartlead id", "channel", "LinkedIn id", "seat")

# field -> the header text that names it (compared after `norm_header`).
# Only the fields this package reads; every other column is ignored.
FIELD_HEADERS: dict[str, str] = {
    "name": "name",
    "status": "Status",
    "instantly_id": "Instantly id",
    "required_vars": "required vars",
    "smartlead_id": "Smartlead id",
    "channel": "channel",
    "linkedin_id": "LinkedIn id",
}
SMARTLEAD_ID_HEADER = FIELD_HEADERS["smartlead_id"]
INSTANTLY_ID_HEADER = "instantly_id"   # what `--rename-b-header` writes (same field, normalised)
CHANNEL_HEADER = FIELD_HEADERS["channel"]

# The id field each provider routes on.
PROVIDER_ID_FIELD = {"instantly": "instantly_id", "smartlead": "smartlead_id"}

# The Status column's three values. `normalise_status` is the only reader.
STATUS_LIVE, STATUS_PLANNING, STATUS_ARCHIVED = "Live", "Planning", "Archived"
STATUSES = (STATUS_LIVE, STATUS_PLANNING, STATUS_ARCHIVED)


class TabHeaderError(ValueError):
    """The header row is missing a column this run needs, or names one
    twice. Raised before any row is read, so nothing is ever read from (or
    written to) a guessed column."""


def norm_header(text: str) -> str:
    """`"Smartlead id"`, `"smartlead_id"`, `" Smartlead-ID "` -> `"smartlead id"`:
    lowercase, trimmed, and spaces, underscores and hyphens all equal."""
    return " ".join(re.sub(r"[\s_\-]+", " ", (text or "").strip().lower()).split())


def column_letter(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    letters = ""
    n = index + 1
    while n:
        n, rem = divmod(n - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return letters


@dataclass(frozen=True)
class TabLayout:
    """Where each field sits in THIS grid, resolved from its header row.
    `index` holds only the fields whose header was found."""
    index: dict[str, int]
    header: tuple[str, ...] = ()

    def has(self, field_name: str) -> bool:
        return field_name in self.index

    def col(self, field_name: str) -> int:
        if field_name not in self.index:
            raise TabHeaderError(f"Campaigns tab has no {FIELD_HEADERS[field_name]!r} column")
        return self.index[field_name]

    def letter(self, field_name: str) -> str:
        return column_letter(self.col(field_name))

    def cell(self, cells: list[str], field_name: str) -> str:
        """`""` when the field has no column or the row is short (the Sheets
        API truncates trailing empty cells, so a short row is normal)."""
        i = self.index.get(field_name)
        if i is None or i >= len(cells):
            return ""
        return (cells[i] or "").strip()


def resolve_layout(header: list[str] | tuple[str, ...], *,
                   required: tuple[str, ...] = ()) -> TabLayout:
    """Every known field's column, by header text. Raises `TabHeaderError`
    when a `required` field has no column, or when one known field's header
    appears in two columns (a write aimed at "the" Smartlead id column must
    never have two candidates)."""
    wanted = {norm_header(text): field_name for field_name, text in FIELD_HEADERS.items()}
    index: dict[str, int] = {}
    for i, text in enumerate(header or ()):
        field_name = wanted.get(norm_header(text))
        if field_name is None:
            continue
        if field_name in index:
            raise TabHeaderError(
                f"Campaigns tab header {FIELD_HEADERS[field_name]!r} appears twice, in "
                f"columns {column_letter(index[field_name])} and {column_letter(i)}; "
                f"refusing to guess which one is real")
        index[field_name] = i
    missing = [f for f in required if f not in index]
    if missing:
        names = ", ".join(repr(FIELD_HEADERS[f]) for f in missing)
        raise TabHeaderError(
            f"Campaigns tab header row has no {names} column (headers read: "
            f"{[h for h in (header or ()) if (h or '').strip()]})")
    return TabLayout(index=index, header=tuple(header or ()))


def required_fields(provider_name: str) -> tuple[str, ...]:
    """What a reconcile run for this provider cannot run without. `channel`
    is required because without it every LinkedIn row would read as Email
    and be reconciled into the email provider."""
    if provider_name not in PROVIDER_ID_FIELD:
        raise ValueError(f"unknown provider {provider_name!r}")
    return ("name", "status", "required_vars", "channel", PROVIDER_ID_FIELD[provider_name])


def normalise_status(raw: str) -> tuple[str, bool]:
    """`(status, recognised)`. Trimmed, case-insensitive: `live` -> Live;
    anything starting `archiv` or `archiev` -> Archived (the live tab says
    "Archieved"); `planning` -> Planning. Blank or anything else reads as
    Planning with `recognised=False`, so the caller can flag the raw value
    rather than silently guess."""
    text = (raw or "").strip().lower()
    if text == "live":
        return STATUS_LIVE, True
    if text.startswith("archiv") or text.startswith("archiev"):
        return STATUS_ARCHIVED, True
    if text == "planning":
        return STATUS_PLANNING, True
    return STATUS_PLANNING, False


_CURRENT_LAYOUT = resolve_layout(CURRENT_HEADER)

# Where the columns sit today, from `CURRENT_HEADER`. Nothing reads a cell by
# these; they are the defaults `id_index`/`id_column` hand a caller with no
# header, and the positions the selftest builds grids with.
COL_NAME = _CURRENT_LAYOUT.col("name")
COL_STATUS = _CURRENT_LAYOUT.col("status")
COL_ID = _CURRENT_LAYOUT.col("instantly_id")
COL_VARS = _CURRENT_LAYOUT.col("required_vars")
COL_SMARTLEAD_ID = _CURRENT_LAYOUT.col("smartlead_id")
COL_CHANNEL = _CURRENT_LAYOUT.col("channel")
COL_LINKEDIN_ID = _CURRENT_LAYOUT.col("linkedin_id")
ID_COLUMN = _CURRENT_LAYOUT.letter("instantly_id")            # "D"
SMARTLEAD_ID_COLUMN = _CURRENT_LAYOUT.letter("smartlead_id")  # "L"
CHANNEL_COLUMN = _CURRENT_LAYOUT.letter("channel")            # "M"

# The tab's channel column (L) selects the provider per row: Email routes
# through Instantly/Smartlead, LinkedIn through the LinkedIn engine (Unipile
# + Convex, tools/linkedin/, provider unipile), which this module never
# reconciles. A blank cell reads as Email so every campaign written before
# this column existed keeps routing exactly as it always did — see
# `row_channel`/`select_channel` below, which are what actually enforce this.
CHANNEL_EMAIL, CHANNEL_LINKEDIN = "Email", "LinkedIn"
PROVIDER_CHANNEL = {"instantly": CHANNEL_EMAIL, "smartlead": CHANNEL_EMAIL}

_PROVIDER_LABEL = {"instantly": "Instantly", "smartlead": "Smartlead"}


def _id_field(provider_name: str) -> str:
    field_name = PROVIDER_ID_FIELD.get(provider_name)
    if field_name is None:
        raise ValueError(f"unknown provider {provider_name!r}")
    return field_name


def id_column(provider_name: str, header: list[str] | tuple[str, ...] | None = None) -> str:
    """The tab column letter holding this provider's authoritative id,
    resolved from `header` (or `CURRENT_HEADER`): D on instantly, L on
    smartlead on the live tab as of 2026-09-30 evening. Raises `ValueError`
    for any other provider
    (`TabHeaderError`, also a `ValueError`, when `header` lacks the column)."""
    field_name = _id_field(provider_name)
    layout = _CURRENT_LAYOUT if header is None else resolve_layout(header, required=(field_name,))
    return layout.letter(field_name)


def id_index(provider_name: str, header: list[str] | tuple[str, ...] | None = None) -> int:
    """The same column, as a 0-indexed grid position (3 on instantly, 11 on
    smartlead from `CURRENT_HEADER`). `tools/planner/sheet.py` imports this;
    pass `header=` whenever a header row is in hand."""
    field_name = _id_field(provider_name)
    layout = _CURRENT_LAYOUT if header is None else resolve_layout(header, required=(field_name,))
    return layout.col(field_name)


def channel_for(provider_name: str) -> str:
    """The tab channel this provider's rows must carry — Email for both
    instantly and smartlead (decisions.md 2026-09-16 18:16: column L
    `channel` selects the provider per campaign row). No provider this tool
    reconciles owns a LinkedIn row."""
    return PROVIDER_CHANNEL.get(provider_name, CHANNEL_EMAIL)


def row_channel(row: "TabRow") -> str:
    """Column L, verbatim. Blank or whitespace-only reads as Email so
    every campaign row written before this column existed keeps routing
    exactly as it always did — the LinkedIn rows are the only ones that
    ever need to say otherwise."""
    value = (row.channel or "").strip()
    return value if value else CHANNEL_EMAIL


def select_channel(rows: list["TabRow"], channel: str) -> tuple[list["TabRow"], list[dict]]:
    """`(kept, excluded)` — an instantly or smartlead run keeps only its own
    channel's rows, so every `LinkedIn` row is excluded. Excluded rows never
    arrive at any stage (the same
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
            excluded.append({"row": row.row, "name": row.name, "channel": rc,
                             "status": row.status})
    return kept, excluded


# ─────────────────────────────────────────────────────────── the vocabulary

# Closed, per-stage, and local to this module: `reasons.py` is the
# ingest/dispatch station vocabulary — different stages, different tool.
VOCABULARY: dict[str, frozenset] = {
    # `table:archived`: the row's Status is Archived (2026-09-30). It stops
    # here, before any stage that can write, so its campaign is never
    # created, adopted, renamed, configured or checked.
    "table": frozenset({"table:bad_name", "table:duplicate_name", "table:archived"}),
    # Smartlead only — the Instantly path never creates this stage.
    # `copy:no_steps` (a `spec.steps` empty check) was removed here (WP12
    # review, 2026-09-15): `copy_doc._parse_steps` guarantees at least one
    # step with at least one variant or raises `CopyDocError` — a
    # `CampaignSpec` with zero steps can never actually reach this stage, so
    # the branch was permanently dead code, closed-vocabulary or not.
    "copy": frozenset({"copy:no_section", "copy:malformed_section", "copy:copy_pending",
                       "copy:unmapped_variable", "copy:multi_variant_unsupported",
                       "copy:required_var_dropped"}),
    # `match:archived_id`: a Live/Planning row carries the same campaign id
    # as an Archived row. Nothing may write to an Archived row's campaign,
    # so the row stops rather than renaming or configuring it.
    # `match:sequence_shape_changed` (2026-10-09): a live campaign whose copy
    # doc section has a different step count, delay or variant count. Only a
    # text edit is ever made in place (`resequence`); a reshape is a new
    # campaign, never a write to one with leads mid-sequence.
    "match": frozenset({"match:id_not_found", "match:no_source", "match:ambiguous_name",
                        "match:archived_id", "match:sequence_shape_changed"}),
    # `apply:row_moved_not_found` / `apply:row_ambiguous` (2026-10-04): the
    # id write-back re-reads the tab and finds the row by NAME right before
    # writing (`locate_row`), because a human may have sorted the tab since
    # the run's own read. No row with that name, or more than one: nothing
    # is written, and the campaign id goes in the detail and the report's
    # `ids_not_written` for a human to paste by hand.
    "apply": frozenset({"apply:api_error", "apply:verify_failed",
                        "apply:sheet_write_failed", "apply:incomplete_build",
                        "apply:row_moved_not_found", "apply:row_ambiguous"}),
    "check": frozenset({"check:missing_id", "check:shared_id",
                        "check:name_mismatch", "check:incomplete_build",
                        "check:copy_pending", "check:vars_missing",
                        "check:not_configured", "check:upstream_refused",
                        "check:variants_mismatch"}),
    "orphans": frozenset({"orphans:not_in_tab"}),
}

# Informational only — never changes a row's fate. `copy:signature_stripped`
# (design §3.2's transformation (b)) is set from `copy_doc.CampaignSpec.
# signature_stripped`, which `copy_doc._parse_section` computes BEFORE
# `strip_signature` deletes the token — this module never re-parses or
# re-derives it (WP12 review fix, 2026-09-15: this flag was previously
# unreachable and the flag list below was the only trace of it).
FLAGS: dict[str, frozenset] = {
    # The first three are smartlead's (`copy_stage`). The last three are
    # retired: HeyReach retired 2026-09-24 (decisions.md 2026-09-24 17:26)
    # and nothing emits them now, but committed reconcile reports under
    # tools/ingest/runs/ carry them, so they stay declared (ledger law,
    # tools/CLAUDE.md).
    "copy": frozenset({"copy:signature_stripped", "copy:unfillable_variable",
                       "copy:variants_dropped",
                       # retired 2026-09-24, history only
                       "copy:delay_defaulted", "copy:no_note_request",
                       "copy:approval_unmarked"}),
    # Smartlead: an empty-id-column row adopted a live campaign purely by
    # exact name match (`plan`'s bottom branch, `_copy_driven(provider_name)`)
    # rather than by a tab-declared id — worth a note on the run report even
    # though it's the correct, intended recovery path (first proven
    # necessary by the 2026-09-15 Smartlead apply that created 35 campaigns
    # and stopped on every schedule write before an id was ever written back).
    "match": frozenset({"match:adopted_by_name"}),
    # A blank or unrecognised Status cell reads as Planning (reconciled,
    # never routed); the flag carries the raw value so a typo is visible.
    "table": frozenset({"table:status_defaulted"}),
}


# ──────────────────────────────────────────────────────────── name grammar

APPROACHES = ("sales", "podcast", "mentorship", "content")
FUNCTIONS = ("Ops", "Leasing", "Maintenance")
LEVELS = ("L1", "L2", "L3", "L4")
SIZE_RE = re.compile(r"^\d+-\d+$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
VAR_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")

# The last token of a `li/` name: which arm of the note-vs-no-note split a
# LinkedIn campaign is (decisions.md 2026-09-16 18:16).
NOTE_FLAGS = ("note", "no-note")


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
    came from — that number is half its identity in the ledger. It is NOT
    where an adopted or created id is written: a human may have sorted the
    tab since, so the write-back finds the row by name in a fresh read
    (`locate_row`).

    `campaign_id` always holds the AUTHORITATIVE id for the provider THIS RUN
    is reconciling — the `Instantly id` column on Instantly, `Smartlead id`
    on Smartlead. `instantly_id` is always the `Instantly id` column
    regardless of provider, READ ONLY, reporting only — it is never the
    field routing or matching reads.

    `status` is the canonical Live / Planning / Archived (`normalise_status`);
    `status_raw` is the cell verbatim; `status_known` is False when a blank
    or unrecognised cell was read as Planning.
    """
    row: int
    name: str
    campaign_id: str
    required_vars: tuple[str, ...]
    status: str
    parts: Name | None = None
    instantly_id: str = ""
    channel: str = ""    # the channel column, verbatim — see `row_channel` for blank -> Email
    status_raw: str = ""
    status_known: bool = True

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


def is_blank_row(cells: list[str], layout: TabLayout) -> bool:
    """A lane separator: nothing in any cell except, possibly, Status. The
    live tab's separator rows (26, 31, 36 on 2026-09-30) carry a Status
    value and nothing else; a row with a name missing but anything else
    filled in is NOT blank, and stops `table:bad_name` as before."""
    status_col = layout.index.get("status")
    return not any((c or "").strip() for i, c in enumerate(cells) if i != status_col)


def tab_rows(grid: list[list[str]], *, provider_name: str = "instantly",
             layout: TabLayout | None = None) -> tuple[list[TabRow], int]:
    """`(rows, blank_row_count)` from a raw cell grid whose first row is the
    header. Blank rows are the tab's lane separators and are not rows — they
    never arrive anywhere, so they can never go missing either.

    Every column is resolved from the grid's own header row (`layout`, or
    `resolve_layout(grid[0], required=required_fields(provider_name))`), so
    a missing required header raises `TabHeaderError` here. `provider_name`
    selects which column is THIS run's authoritative id; the `Instantly id`
    column is ALSO captured into `TabRow.instantly_id` whenever it exists,
    since that column never stops being readable history.
    """
    if layout is None:
        layout = resolve_layout(grid[0] if grid else [],
                                required=required_fields(provider_name))
    id_field = _id_field(provider_name)
    rows: list[TabRow] = []
    blanks = 0
    for index, cells in enumerate(grid, start=1):
        if index == 1:
            continue  # the header
        if is_blank_row(cells, layout):
            blanks += 1
            continue
        status_raw = layout.cell(cells, "status")
        status, known = normalise_status(status_raw)
        rows.append(TabRow(
            row=index,
            name=layout.cell(cells, "name"),
            campaign_id=layout.cell(cells, id_field),
            instantly_id=layout.cell(cells, "instantly_id"),
            required_vars=_split_vars(layout.cell(cells, "required_vars")),
            status=status,
            status_raw=status_raw,
            status_known=known,
            channel=layout.cell(cells, "channel"),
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


def write_id_cell(sheet_id: str, row_number: int, value: str, *, column: str) -> None:
    """Write one value into one cell of one row. A single-cell range on
    purpose, and `column` has no default: every caller passes the letter it
    resolved from the tab's own header row, so a write can never land in
    Status (or any other human column) because a column moved. Used for
    both a row's id cell and (rarely, and only with a human's explicit
    opt-in) a header cell — `main()` is the only caller that ever passes
    `row_number=1`."""
    rng = f"'{TAB}'!{column}{row_number}"
    _run([GSHEETS, "update", sheet_id, rng, json.dumps([[value]])])


class RowLocateError(Exception):
    """`locate_row` could not name exactly one row to write to. `reason` is
    the closed apply-stage code the row stops with."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(detail)
        self.reason = reason


def locate_row(grid: list[list[str]], name: str, field_name: str) -> tuple[int, str]:
    """`(sheet row number, column letter)` of `field_name`'s cell in THE row
    named `name`, in a grid read just now — never the row number the run
    captured at its start, because a human may have sorted the tab since.
    The column comes from this grid's own header, so a column moved in the
    meantime is followed too.

    Archived rows are never candidates (they are never written, and a
    Planning row may legitimately reuse an Archived row's name). No
    candidate raises `apply:row_moved_not_found`, two or more raise
    `apply:row_ambiguous`; a broken header raises `TabHeaderError`."""
    layout = resolve_layout(grid[0] if grid else [], required=("name", "status", field_name))
    hits = [n for n, cells in enumerate(grid[1:], start=2)
            if layout.cell(cells, "name") == name
            and normalise_status(layout.cell(cells, "status"))[0] != STATUS_ARCHIVED]
    if not hits:
        raise RowLocateError("apply:row_moved_not_found",
                             f"no row named {name!r} on the tab at write time")
    if len(hits) > 1:
        raise RowLocateError("apply:row_ambiguous",
                             f"rows {', '.join(map(str, hits))} are all named {name!r} "
                             f"at write time")
    return hits[0], layout.letter(field_name)


def refuse_unknown_header(current: str, expected: str, column: str) -> str | None:
    """Guards an id column's header before anything is ever written under
    `--apply`: `None` means it is blank or already says `expected` (safe to
    (re)write); a string is the refusal message and the run must stop, exit
    2 — never overwrite a column a human is using for something else.
    `refuse_unknown_k1` is a thin wrapper over this for its own column.
    Since 2026-09-30 `main()` no longer writes a missing K1 header: columns
    are found by header text, so a tab without a `Smartlead id` header
    refuses to run (`TabHeaderError`) instead. Kept for its callers."""
    if current and current != expected:
        return (f"column {column}1 already holds {current!r}, not "
                f"{expected!r} — refusing to overwrite an unknown column")
    return None


def refuse_unknown_k1(current: str) -> str | None:
    return refuse_unknown_header(current, SMARTLEAD_ID_HEADER, SMARTLEAD_ID_COLUMN)


# ──────────────────────────────────────────────────────────── stage: table

def table_stage(stage, rows: list[TabRow]) -> list[TabRow]:
    """Every non-blank row arrives; a row survives with a parsed name and a
    name no earlier row already used.

    An Archived row stops `table:archived` first, before its name is even
    parsed: it never reaches `copy`, `match`, `apply` or `check`, and it
    never claims a name (a Planning row reusing an archived row's name is
    not a duplicate). A Live or Planning row whose Status cell was blank or
    unrecognised is flagged `table:status_defaulted` with the raw value."""
    stage.arrive(rows)
    survivors: list[TabRow] = []
    first_seen: dict[str, int] = {}
    for row in rows:
        if row.status == STATUS_ARCHIVED:
            detail = f"status {row.status_raw!r}"
            if row.campaign_id:
                detail += f"; campaign {row.campaign_id} left untouched"
            stage.stop(row, "table:archived", detail)
            continue
        if not row.status_known:
            stage.flag(row, "table:status_defaulted",
                       f"status {row.status_raw!r} read as {STATUS_PLANNING}")
        parts, why = parse_name(row.name)
        if parts is None:
            stage.stop(row, "table:bad_name", why)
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


def workspace_views(provider, provider_name: str) -> list[CheckView]:
    """The cheap workspace inventory — ONE list call. On Instantly,
    `campaigns_raw()` already carries sequences and senders (the full
    check-ready shape); on Smartlead, `campaigns()` is the bare list endpoint
    (id/name/status only, empty steps/senders by construction) because a
    Smartlead campaign read is four requests and the observed rate limit is
    200 per window — the richer per-row view for `check` is built separately,
    only for the ids rows actually resolve to (see `reconcile`)."""
    if provider_name == "smartlead":
        return [view_from_smartlead(c) for c in provider.campaigns()]
    return [view_from_instantly(c) for c in provider.campaigns_raw()]


def expected_vars(row: TabRow, provider_name: str) -> tuple[str, ...]:
    """The tab's `required vars` are written in Instantly's spelling
    (`firstName`) on both email providers; on Smartlead the copy itself is
    renamed through `copy_doc.VAR_RENAMES` (`{{first_name}}`), so the
    comparison has to rename the tab's side too or every Smartlead row
    fails `check:vars_missing` on a spelling difference that isn't a
    defect."""
    if provider_name != "smartlead":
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


# ──────────────────────────────────────────────────────────── stage: match

@dataclass
class Action:
    """What this run decided about one tab row, and why."""
    row: TabRow
    action: str                      # unchanged | rename | adopt | create | resequence | stopped
    campaign_id: str | None = None   # the campaign this row already resolves to
    current_name: str | None = None  # what the provider calls it today
    source_id: str | None = None     # (Instantly only) the campaign a `create` clones
    source_row: int | None = None
    source_why: str = ""
    stop: str | None = None          # match:id_not_found | match:no_source | copy:*
    detail: str = ""
    applied_id: str | None = None    # the id an apply actually produced
    flag: str | None = None          # match:adopted_by_name — informational, never a stop
    changes: list = field(default_factory=list)  # resequence: every text change, `text_changes`
    status_before: str | None = None # resequence: the campaign's status when planned / applied
    status_after: str | None = None  # resequence: the status read back after the edit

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
    """Smartlead builds a `create` row's copy from the doc (never a cloned
    sibling campaign), so it needs `plan()`'s ambiguity-checked
    adopt-by-name branch (WP12's Smartlead incident) and skips the
    Instantly clone-source pass entirely — `match:no_source` can never fire
    for it."""
    return provider_name == "smartlead"


def plan(rows: list[TabRow], by_id: dict[str, CheckView],
         by_name: dict[str, CheckView], *, provider_name: str = "instantly",
         archived_ids: set[str] | frozenset[str] = frozenset()) -> list[Action]:
    """One action per surviving row, in tab order. Pure — no client, no
    sheet — so the selftest exercises the whole decision without a network
    call.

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

    `archived_ids` are the campaign ids Archived rows carry (they never
    reach this function themselves — `table_stage` stops them). They count
    as declared, so no adopt branch can ever take one, and a Live/Planning
    row naming one in its own id cell stops `match:archived_id` rather than
    being renamed or configured: nothing may write to an Archived row's
    campaign.
    """
    actions: list[Action] = []
    claimed: dict[str, TabRow] = {}
    declared = {row.campaign_id for row in rows if row.campaign_id} | set(archived_ids)
    name_counts = Counter(v.name for v in by_id.values() if v.name)

    for row in rows:
        cid = row.campaign_id
        if cid and cid in archived_ids:
            actions.append(Action(row, "stopped", stop="match:archived_id",
                                  detail=f"{cid} is an Archived row's campaign"))
            continue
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


# ─────────────────────────────────────────────── resequence (2026-10-09)

def _shape(steps) -> list[tuple[int, int]]:
    """`(delay_after_days, variant count)` per step — what an in-place edit
    must never change."""
    return [(s.delay_after_days, len(s.variants)) for s in steps]


def text_changes(expected, actual) -> list[dict]:
    """PURE: every subject/body the copy doc (`expected`) words differently
    from the live campaign (`actual`), same shape assumed. `kind` is
    `append` when the new text is the old text plus a tail (`added`), else
    `rewrite` (`old`/`new` both kept), so a dry run shows exactly what an
    apply would put in front of leads."""
    out: list[dict] = []
    for i, (exp_step, act_step) in enumerate(zip(expected, actual), start=1):
        for j, (ev, av) in enumerate(zip(exp_step.variants, act_step.variants)):
            for fld, new, old in (("subject", ev.subject, av.subject),
                                  ("body", ev.body, av.body)):
                if new == old:
                    continue
                change = {"step": i, "variant": smartlead._variant_label(j), "field": fld}
                if old and new.startswith(old):
                    change.update(kind="append", added=new[len(old):])
                else:
                    change.update(kind="rewrite", old=old, new=new)
                out.append(change)
    return out


def resequence_plan(provider, actions: list[Action], specs: dict | None, *,
                    variant_policy: str = "all") -> None:
    """Smartlead only, between `plan` and `match_stage`. An `unchanged` row
    (id present, name right) whose live sequence no longer matches its
    copy doc section becomes `resequence`: the doc is the copy source, so
    an edit to it reaches a campaign that already exists (before this, only
    an `adopt` rewrote a sequence and a named campaign reported
    `check:variants_mismatch` forever).

    TEXT ONLY. A different step count, delay or variant count stops the row
    `match:sequence_shape_changed`: leads part-way through a running
    campaign keep their step only if the steps stay the same steps, so a
    reshape is a new campaign. Reads one campaign per row (four requests);
    the check stage reuses the provider's cache."""
    for a in actions:
        if a.stop or a.action != "unchanged" or not a.campaign_id:
            continue
        spec = (specs or {}).get(a.row.name)
        if spec is None:
            continue
        live = provider.campaign(a.campaign_id)
        if live is None or not live.steps:
            continue  # check_stage judges a missing / empty campaign
        expected = _expected_smartlead_steps(spec, variant_policy=variant_policy)
        if not _variants_mismatch(expected, live.steps):
            continue
        if _shape(expected) != _shape(live.steps):
            a.action, a.stop = "stopped", "match:sequence_shape_changed"
            a.detail = (f"copy doc {_shape(expected)} vs live {_shape(live.steps)} "
                        f"((delay, variants) per step); only text is edited in place")
            continue
        a.action = "resequence"
        a.changes = text_changes(expected, live.steps)
        a.status_before = live.status
        kinds = Counter(c["kind"] for c in a.changes)
        a.detail = (", ".join(f"{n} {k}" for k, n in sorted(kinds.items()))
                    + f" (campaign {live.status})")


def _resequence(provider, a: Action, spec, *, variant_policy: str = "all") -> list[str]:
    """One in-place text edit, read back. Returns the problems (empty =
    verified). The edit carries every live step id and variant id
    (`smartlead.sequence_ids`), so in-flight leads keep their step and A/B
    stats keep their variant. Smartlead refuses a sequence edit while
    ACTIVE, so an ACTIVE campaign goes through `provider.activate(cid,
    apply_change=...)` — pause, edit, START, the resume guaranteed even when
    the edit raises. Any other status (drafted, paused, completed) is
    edited directly and NEVER started: `activate` would START it."""
    invalidate = getattr(provider, "invalidate", None)
    if callable(invalidate):
        invalidate(a.campaign_id)
    live = provider.campaign(a.campaign_id)
    if live is None:
        return [f"campaign {a.campaign_id} vanished"]
    expected = list(_expected_smartlead_steps(spec, variant_policy=variant_policy))
    if _shape(expected) != _shape(live.steps):
        return [f"shape changed since the plan: copy doc {_shape(expected)} vs live "
                f"{_shape(live.steps)}"]
    ids = smartlead.sequence_ids((live.raw or {}).get("sequences") or [])
    # No ids = Smartlead would write NEW step/variant rows, which is exactly
    # the re-send / lost-progress risk this action exists to avoid. Refuse.
    if (not ids or any(sid is None for sid, _v in ids)
            or any(vid is None for _sid, vs in ids for vid in vs)):
        return [f"no live step/variant ids for campaign {a.campaign_id}; refusing an edit "
                f"that would create new sequence rows"]
    a.status_before = live.status

    def change() -> None:
        provider.set_sequence(a.campaign_id, expected, ids=ids)

    if live.status == "active":
        provider.activate(a.campaign_id, apply_change=change)
    else:
        change()
    if callable(invalidate):
        invalidate(a.campaign_id)
    after = provider.campaign(a.campaign_id)
    if after is None:
        return [f"campaign {a.campaign_id} vanished after the edit"]
    a.status_after = after.status
    problems = []
    mismatch = _variants_mismatch(tuple(expected), after.steps)
    if mismatch:
        problems.append(f"read-back: {mismatch}")
    if after.status != live.status:
        problems.append(f"status {live.status} -> {after.status}")
    if ids and smartlead.sequence_ids((after.raw or {}).get("sequences") or []) != ids:
        problems.append("step/variant ids changed (not an in-place edit)")
    return problems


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
            # Luka, 2026-10-08: an out-of-office reply must not end the
            # sequence for good. Smartlead's AI reads the return date and
            # restarts the lead then (`autoReactivateOOO`; it cannot be on
            # together with `autoCategorizeOOO`, a live 400 said so).
            "out_of_office_detection_settings": {
                "ignoreOOOasReply": False, "autoCategorizeOOO": False, "autoReactivateOOO": True},
            # Luka, 2026-10-09 ("turn it on"): Smartlead's AI categorises an
            # out-of-office reply as Out Of Office, which is what lets
            # autoReactivateOOO restart that lead. Proven on dev 4103565
            # 2026-10-09 (an OOO reply read category 6, lead INPROGRESS);
            # with the list empty, 17 production OOO replies on 10-08/09 all
            # ended COMPLETED and uncategorised.
            "ai_categorisation_options": [smartlead.OOO_CATEGORY_ID],
            # Luka, 2026-10-12: new leads go before due follow-ups.
            "follow_up_percentage": smartlead.FOLLOW_UP_PERCENTAGE,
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


def apply_actions(provider=None, actions: list[Action] | None = None, stage=None, *,
                  sheet_id: str = SHEET_ID, write_cell=write_id_cell,
                  read_grid=read_tab,
                  log=None, client=None, provider_name: str = "instantly",
                  specs: dict | None = None,
                  variant_policy: str = "all",
                  incomplete: list[dict] | None = None,
                  unwritten: list[dict] | None = None) -> None:
    """The only thing that writes. Rows that need no write (`unchanged`)
    never arrive — this stage's population is exactly the work.

    **Every id write-back re-reads the tab first** (`read_grid(sheet_id)`,
    2026-10-04) and writes to the row whose name matches, in the id column
    that fresh header names (`locate_row`) — never to `a.row.row`, the
    number captured at the start of the run, because a human may have
    sorted the tab since. No such row, or two, stops the row
    `apply:row_moved_not_found` / `apply:row_ambiguous` with nothing
    written; the id goes in the stop's detail and in `unwritten`.

    Order for a create is POST, verify, then the sheet write-back. If the
    write-back fails the campaign exists but the tab doesn't know it: the
    next run sees a row with no id and a campaign with its exact name, and
    adopts it. The duplicate this would otherwise create is what the `adopt`
    action exists to prevent.

    `client=` is a deprecated alias for `provider=`, kept for one wave
    (WP10 §2.9). No code path here ever calls `add_lead()` or
    `pause_lead()`/`unsubscribe_lead()` for ANY provider, and nothing here
    ever STARTS a campaign: a created Smartlead campaign is left DRAFTED for
    the go rows in loop-ledger.md. The one `provider.activate()` call is a
    `resequence` of a campaign that is ALREADY ACTIVE (`_resequence`):
    Smartlead refuses a sequence edit while active, so it is paused, edited
    and started again; any other status is edited without a status write.
    """
    provider = provider if provider is not None else client
    if getattr(provider, "dry_run", False):
        # Writes go through provider methods directly, which do not honour a
        # dry-run flag on their own. Refuse rather than half-apply.
        raise RuntimeError("apply_actions needs a live client; this one is dry_run")
    todo = [a for a in actions if a.action in ("rename", "adopt", "create", "resequence")]
    stage.arrive([a.row for a in todo])
    say = log or (lambda *_: None)
    id_field = _id_field(provider_name)

    def write_back(a: Action, cid: str) -> bool:
        """`cid` into the id cell of the row named `a.row.name` in a fresh
        read. False, with the row stopped and `cid` recorded, when it
        could not be written."""
        try:
            row_number, letter = locate_row(read_grid(sheet_id), a.row.name, id_field)
        except RowLocateError as e:
            reason, why = e.reason, str(e)
        except Exception as e:
            reason, why = "apply:sheet_write_failed", f"re-read before write: {_error_head(e)}"
        else:
            try:
                write_cell(sheet_id, row_number, cid, column=letter)
                return True
            except Exception as e:
                reason, why = "apply:sheet_write_failed", _error_head(e)
        stage.stop(a.row, reason, f"campaign {cid} NOT written to the tab ({why}); paste it "
                                  f"by hand into the {FIELD_HEADERS[id_field]!r} cell of "
                                  f"{a.row.name!r}")
        if unwritten is not None:
            unwritten.append({"row": a.row.row, "name": a.row.name, "id": cid,
                              "reason": reason, "detail": why})
        return False

    for a in todo:
        if a.action == "resequence":
            spec = (specs or {}).get(a.row.name)
            if spec is None:
                stage.stop(a.row, "apply:api_error", "no copy spec for this row at apply time")
                continue
            try:
                problems = _resequence(provider, a, spec, variant_policy=variant_policy)
            except Exception as e:
                stage.stop(a.row, "apply:api_error", _error_head(e))
                continue
            if problems:
                stage.stop(a.row, "apply:verify_failed", "; ".join(problems))
                continue
            stage.pass_on(a.row)
            say(f"resequenced {a.campaign_id} ({a.row.name}): {len(a.changes)} text "
                f"change(s), status {a.status_before} -> {a.status_after}")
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
                if not write_back(a, a.campaign_id):
                    continue
                a.applied_id = a.campaign_id
                stage.pass_on(a.row)
                say(f"adopted {a.campaign_id} into {a.row.name} "
                    f"(smartlead, remaining config applied)")
                continue

            # Instantly: the campaign was already fully configured by this
            # tool's own earlier create — adopting purely reconnects the id.
            if not write_back(a, a.campaign_id):
                continue
            a.applied_id = a.campaign_id
            stage.pass_on(a.row)
            say(f"adopted {a.campaign_id} into {a.row.name}")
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
                if copy_doc.uses_per_lead_copy(spec):
                    # DS-7: a per-lead row (the 4 sales magnet campaigns,
                    # `subject_1`/`email_1`/`email_2`/`email_3`) cannot wait
                    # for WP13's later sender pass the way a normal content/
                    # podcast create does. It has no WP13 step in this
                    # loop, and the spec requires senders at create (§3.11:
                    # "senders = referrals.prod_senders(provider) at create
                    # (138 today)"). Lazy import: referrals imports this
                    # module's sibling `smartlead`, never this module, so
                    # there's no cycle, but keeping it inside the per-lead
                    # branch means a normal (non-sales) reconcile run never
                    # pays for the fleet lookups `prod_senders` makes.
                    from . import referrals
                    config = {**config, "senders": referrals.prod_senders(provider)}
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
            if not write_back(a, campaign.id):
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
        if not write_back(a, new_id):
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
                id_letter: str | None = None) -> tuple[str, str]:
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
        return ("check:missing_id",
                f"no {label} id in column {id_letter or id_column(provider_name)}")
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
    present = set(VAR_RE.findall(blob))
    missing = [v for v in expected_vars(row, provider_name) if v not in present]
    if missing:
        return "check:vars_missing", ",".join(missing)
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
                id_letter: str | None = None) -> list[dict]:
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
        if cid and a.stop == "match:archived_id":
            # The row's id is an Archived row's campaign. Never judged
            # against it: a pass here would call a row routable into a
            # campaign nothing may touch.
            reason = "check:upstream_refused"
            detail = f"refused at match this run ({a.stop}): {a.detail}".strip()
        elif cid and a.stop and a.stop.startswith("copy:"):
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
                                        id_letter=id_letter)
        if reason:
            stage.stop(a.row, reason, detail)
        else:
            stage.pass_on(a.row)
        results.append({"row": a.row.row, "name": a.row.name, "id": cid,
                        "status": a.row.status, "reason": reason, "detail": detail})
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


def verdict_by_status(checks: list[dict]) -> dict[str, dict]:
    """`routing_verdict` split by row Status: `{"Live": {...}, "Planning":
    {...}}`, both always present (a status with no rows reads 0 of 0).
    Only Live rows route leads, so the go checklist (`cutover.py`) reads
    Live as its go condition and reports Planning beside it. Archived rows
    never reach `check`, so they have no verdict here."""
    return {status: routing_verdict([c for c in checks if c.get("status") == status])
            for status in (STATUS_LIVE, STATUS_PLANNING)}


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

    `tab_ids` includes every Archived row's id (`reconcile` adds them), so
    an archived campaign passes here: the tab still knows it, it is just
    not in use.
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
    unwritten: list[dict] = field(default_factory=list)       # ids apply could not put on the tab
    excluded_rows: list[dict] = field(default_factory=list)   # select_channel's other pile
    archived_rows: list[dict] = field(default_factory=list)   # this channel's table:archived stops
    archived_ids: set[str] = field(default_factory=set)       # every Archived row's id, any channel
    archived_campaigns: int = 0      # workspace campaigns kept out of orphans by archived_ids
    id_letter: str = ""              # the id column THIS tab's header resolved to

    @property
    def failed_checks(self) -> list[dict]:
        return [c for c in self.checks if c["reason"]]

    def status_counts(self) -> dict[str, int]:
        """Rows of THIS run's channel by Status (Archived included; the
        other channel's rows are in `excluded_rows`)."""
        counts = Counter(r.status for r in self.rows if r.row not in
                         {e["row"] for e in self.excluded_rows})
        return {s: counts.get(s, 0) for s in STATUSES}


def reconcile(provider, grid: list[list[str]], *, apply: bool = False,
             sheet_id: str = SHEET_ID, write_cell=write_id_cell, read_grid=read_tab,
             log=None,
             provider_name: str = "instantly",
             specs: dict | None = None,
             variant_policy: str = "all", content_copy: str = "doc",
             copy_doc_errors: dict[str, str] | None = None,
             only: tuple[str, ...] = ()) -> Run:
    """table -> [copy] -> match -> [apply] -> check -> orphans, in that
    order. `copy` runs for Smartlead only (`copy_stage`, `CampaignSpec`);
    the Instantly report shape is unchanged.

    The channel filter (`select_channel`) runs BETWEEN `tab_rows` and
    `table_stage`: an instantly/smartlead run never sees a `LinkedIn` row.
    Excluded rows never arrive at any stage; the count lives on
    `Run.excluded_rows`, the rows themselves in the run report's
    `extra["excluded_rows"]`.

    `check` runs last so that a dry run judges CURRENT provider state (what
    an apply would fix) and an apply judges the state it just produced (the
    verdict).

    Columns come from the grid's own header row (`resolve_layout`); a
    missing required header raises `TabHeaderError` before any stage runs.
    Archived rows stop at `table`; every Archived row's id (either channel)
    is protected from adoption (`plan`'s `archived_ids`) and kept out of
    `orphans`.

    `grid` is the start-of-run read. Under `apply`, every id write-back
    re-reads the tab with `read_grid` and targets the row by name, never by
    `grid`'s row number (`apply_actions`); ids it could not write land in
    `Run.unwritten`.

    `only` (DS-7, repeatable `--only NAME` on the CLI): when non-empty,
    every stage after the header read sees only the rows whose exact name
    is in this set, a scoped run against a handful of rows (the 4 sales
    magnet campaigns, say) without the full tab's actions, checks or apply
    touching anything else. `run.rows` reflects the narrowing, so blank/
    excluded/archived counts in the report are the scoped counts, not the
    whole-tab ones. The orphan sweep is the one exception: it recomputes a
    throwaway, unscoped `table_stage` + `plan()` pass over the WHOLE tab
    (pure, no client, no sheet, never `run.ledger`, never copy_stage,
    apply_actions or check_stage) so a row this run never touched still
    owns its campaign, by id or by name adopt, exactly as an unscoped run
    would, and is never reported as a stranger just because it sits
    outside `only`.
    """
    run = Run(ledger=Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS))
    layout = resolve_layout(grid[0] if grid else [], required=required_fields(provider_name))
    run.id_letter = layout.letter(_id_field(provider_name))
    all_rows, run.blanks = tab_rows(grid, provider_name=provider_name, layout=layout)
    run.rows = all_rows
    if only:
        wanted = set(only)
        run.rows = [r for r in run.rows if r.name in wanted]
    run.archived_ids = {r.campaign_id for r in run.rows
                        if r.status == STATUS_ARCHIVED and r.campaign_id}
    channel_rows, run.excluded_rows = select_channel(run.rows, channel_for(provider_name))
    run.archived_rows = [{"row": r.row, "name": r.name, "id": r.campaign_id or None,
                          "status_raw": r.status_raw}
                         for r in channel_rows if r.status == STATUS_ARCHIVED]
    table_survivors = table_stage(run.ledger.stage("table"), channel_rows)

    if provider_name == "smartlead":
        match_input, copy_refused = copy_stage(
            run.ledger.stage("copy"), table_survivors, specs or {},
            variant_policy=variant_policy, content_copy=content_copy,
            copy_doc_errors=copy_doc_errors)
    else:
        match_input, copy_refused = table_survivors, []

    workspace = workspace_views(provider, provider_name)
    by_id = {v.id: v for v in workspace if v.id}
    by_name: dict[str, CheckView] = {}
    for v in workspace:
        by_name.setdefault(v.name or "", v)

    plan_actions = plan(match_input, by_id, by_name, provider_name=provider_name,
                        archived_ids=run.archived_ids)
    if provider_name == "smartlead":
        resequence_plan(provider, plan_actions, specs, variant_policy=variant_policy)
    match_stage(run.ledger.stage("match"), plan_actions)
    run.actions = plan_actions + copy_refused

    if apply:
        apply_actions(provider, [a for a in plan_actions if not a.stop],
                      run.ledger.stage("apply"), sheet_id=sheet_id,
                      write_cell=write_cell, read_grid=read_grid, log=log,
                      provider_name=provider_name, specs=specs,
                      variant_policy=variant_policy, incomplete=run.incomplete,
                      unwritten=run.unwritten)
        workspace = workspace_views(provider, provider_name)
        by_id = {v.id: v for v in workspace if v.id}

    if provider_name == "smartlead":
        # Per-row fetch only for the ids rows actually resolve to — a
        # Smartlead campaign read is four requests and the cheap list call
        # above carries no sequence/sender detail to judge from. An Archived
        # row's campaign is never fetched (`check_stage` never judges it).
        check_by_id: dict[str, CheckView] = {}
        for a in run.actions:
            cid = a.effective_id
            if not cid or cid in check_by_id or cid in run.archived_ids:
                continue
            full = provider.campaign(cid)
            if full is not None:
                check_by_id[cid] = view_from_smartlead(full)
    else:
        check_by_id = by_id

    run.checks = check_stage(run.ledger.stage("check"), run.actions, check_by_id,
                             provider_name=provider_name, incomplete=run.incomplete,
                             specs=specs, variant_policy=variant_policy,
                             id_letter=run.id_letter)
    tab_ids = {a.effective_id for a in run.actions if a.effective_id} | run.archived_ids
    if only:
        # The orphan sweep is the one stage `only` never narrows (its own
        # docstring above): a row outside `only` is never planned or
        # applied THIS run, but it still owns its campaign on an unscoped
        # run, by id or (Smartlead) by the same ambiguity-checked name
        # adopt `plan()` always runs. Recomputing that shadow plan over
        # the WHOLE tab, through the same `table_stage` + `plan()` pure
        # pair (a throwaway ledger, never `run.ledger`; never copy_stage,
        # apply_actions or check_stage, so nothing outside `only` is
        # checked, applied or reported on) gives the exact set an unscoped
        # run would have protected, id-declared or name-adopted alike.
        whole_channel_rows, _ = select_channel(all_rows, channel_for(provider_name))
        whole_archived_ids = {r.campaign_id for r in all_rows
                              if r.status == STATUS_ARCHIVED and r.campaign_id}
        whole_table_survivors = table_stage(
            Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS).stage("table"),
            whole_channel_rows)
        whole_actions = plan(whole_table_survivors, by_id, by_name, provider_name=provider_name,
                             archived_ids=whole_archived_ids)
        # `campaign_id` here, never `effective_id`: a row outside `only` is
        # never applied this run, so it has no `applied_id` to wait for;
        # `plan()`'s own match (declared id, or Smartlead's ambiguity-
        # checked name adopt) is already the final word for it.
        tab_ids |= {a.campaign_id for a in whole_actions if a.campaign_id} | whole_archived_ids
    run.orphans, run.ignored = orphans_stage(
        run.ledger.stage("orphans"), workspace, tab_ids)
    run.archived_campaigns = sum(1 for v in workspace if v.id in run.archived_ids)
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
        elif a.action == "resequence":
            source, reason = _short(a.campaign_id), f"copy text: {a.detail}"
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
               ignored: int, *, archived_rows: list[dict] | None = None,
               archived_campaigns: int = 0) -> None:
    print(plan_table(actions))
    if archived_rows:
        print(f"\narchived: {len(archived_rows)} rows skipped at table (table:archived), "
              f"{archived_campaigns} of their campaigns kept out of orphans")

    counts: dict[str, int] = {}
    for a in actions:
        counts[a.stop or a.action] = counts.get(a.stop or a.action, 0) + 1
    print("\nplan: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))

    reseq = [a for a in actions if a.action == "resequence"]
    if reseq:
        print(f"\nresequence: {len(reseq)} campaign(s), text edited in place")
        for a in reseq:
            print(f"  row{a.row.row:<3} {a.campaign_id}  {a.row.name}  status "
                  f"{a.status_before}" + (f" -> {a.status_after}" if a.status_after else ""))
            for c in a.changes:
                what = (f"appends {c['added']!r}" if c["kind"] == "append"
                        else f"rewrites {c['old'][:60]!r} -> {c['new'][:60]!r}")
                print(f"      step {c['step']} {c['variant']} {c['field']}: {what}")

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

    Deliberately defines NO `add_lead` or `assign_accounts` — a stray call
    from this package is an AttributeError, not a silent success (guardrail:
    this package never pushes a lead, under any flag). `activate` exists
    only for `resequence` (2026-10-09) and RAISES unless the campaign is
    already active and an edit is passed: this package never starts a
    draft, paused or completed campaign.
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

    def invalidate(self, cid=None) -> None:
        self.calls.append(("invalidate", str(cid)))

    def activate(self, cid, apply_change=None) -> None:
        """Pause -> edit -> start, exactly the real `activate`'s active
        branch; anything else is a test failure, raised loudly."""
        campaign = self._campaigns.get(str(cid))
        status = campaign.status if campaign else "unknown"
        self.calls.append(("activate", str(cid), status))
        if status != "active" or apply_change is None:
            raise AssertionError(f"fake smartlead: activate({cid}) on a {status} campaign "
                                 f"(edit given: {apply_change is not None})")
        self.calls.append(("pause", str(cid)))
        try:
            apply_change()
        finally:
            self.calls.append(("start", str(cid)))
            self.reactivations += 1

    def set_sequence(self, cid, steps: list[Step], *, ids=None) -> None:
        self.calls.append(("set_sequence", str(cid), copy.deepcopy(steps)))
        if ids is not None:
            self.calls.append(("set_sequence_ids", str(cid), list(ids)))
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
        "| bcc_list | luka+crm@riverwelldata.com |",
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
    check("instantly column defaults to the live tab's D (B is Status, C Approach)",
          id_column("instantly"), "D")
    check("smartlead column defaults to the live tab's L", id_column("smartlead"), "L")
    check("instantly index (tools/planner/sheet.py's import) is 3", id_index("instantly"), 3)
    check("smartlead index (tools/planner/sheet.py's import) is 11", id_index("smartlead"), 11)
    check("given the fixtures' header (no Approach column), the letters are C and K",
          (id_column("instantly", read_fixture(Path(__file__).resolve().parent / "fixtures"
                                               / "campaigns_tab.csv")[0]),
           id_column("smartlead", read_fixture(Path(__file__).resolve().parent / "fixtures"
                                               / "wp12-campaigns-tab-smartlead.csv")[0])),
          ("C", "K"))
    check("instantly index", id_index("instantly"), COL_ID)
    check("smartlead index", id_index("smartlead"), COL_SMARTLEAD_ID)
    try:
        id_column("carrier-pigeon")
        check("unknown provider raises", "no exception", "ValueError")
    except ValueError:
        check("unknown provider raises", True, True)
    # tools/planner/sheet.py turns this ValueError into its own SheetError.
    try:
        id_index("heyreach")
        check("retired provider heyreach (2026-09-24) has no id column",
              "no exception", "ValueError")
    except ValueError:
        check("retired provider heyreach (2026-09-24) has no id column", True, True)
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
          tab_rows([list(CURRENT_HEADER), ["podcast/L4/Owner/11-250/podcast", "Planning", "x"]]
                   )[0][0].required_vars,
          ())
    check("required vars split, '-' means none",
          (_split_vars("firstName, outreach_hook"), _split_vars("-"), _split_vars("")),
          (("firstName", "outreach_hook"), (), ()))
    check("tab_campaign_ids: first row wins a shared id",
          tab_campaign_ids(rows)["c-podcast"], "podcast/L4/Owner/11-250/podcast")
    check("instantly_id is captured even when it's also the routing column",
          rows[0].instantly_id, rows[0].campaign_id)

    sl_fixture = Path(__file__).resolve().parent / "fixtures" / "wp12-campaigns-tab-smartlead.csv"
    sl_rows, sl_blanks = tab_rows(read_fixture(sl_fixture), provider_name="smartlead")
    check("smartlead tab: 11 rows, no blanks", (len(sl_rows), sl_blanks), (11, 0))
    check("smartlead tab: campaign_id reads column K",
          sl_rows[0].campaign_id, "sl-unchanged")
    check("smartlead tab: instantly_id still reads the Instantly id column (blank here)",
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
        return TabRow(n, name, cid, vars_, STATUS_PLANNING, parse_name(name)[0])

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

    row = TabRow(2, "sales/Ops/L3/Head/11-250/owner-reporting", "c1", ("firstName",),
                 STATUS_PLANNING)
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
                  write_cell=lambda s, r, v, column=ID_COLUMN: written.append((r, v, column)),
                  read_grid=lambda _s: read_fixture(fixture))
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
    check("ids are written back into the fixture's Instantly id column C (B is Status)",
          [(r, col) for r, _, col in written], [(4, "C"), (5, "C"), (6, "C"), (8, "C"), (9, "C")])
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

    apply_actions(fake4, adopts, sheet_stage, sheet_id="fake", write_cell=_boom,
                  read_grid=lambda _s: read_fixture(fixture))
    check("a failed sheet write is sheet_write_failed",
          {s.reason for s in sheet_stage._stopped}, {"apply:sheet_write_failed"})

    print("\nthe whole instantly run, applied against the fake (convergence)")
    grid = read_fixture(fixture)
    converged = FakeInstantly(_fixture_workspace())
    cells: list[tuple] = []
    run = reconcile(converged, grid, apply=True, sheet_id="fake",
                    write_cell=lambda s, r, v, column=ID_COLUMN: cells.append((r, v, column)),
                    read_grid=lambda _s: grid)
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
          expected_vars(TabRow(2, "x", "id", ("firstName", "location"), STATUS_PLANNING),
                        "smartlead"),
          ("first_name", "location"))
    check("expected_vars is a no-op on instantly",
          expected_vars(TabRow(2, "x", "id", ("firstName",), STATUS_PLANNING), "instantly"),
          ("firstName",))

    print("\nstage: copy — variant_policy=all (default)")
    sl_grid = read_fixture(sl_fixture)
    sl_all_rows, _ = tab_rows(sl_grid, provider_name="smartlead")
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
        "| bcc_list | luka+crm@riverwelldata.com |\n| text_only | true |\n"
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
              required_vars=("firstName", "location"), status=STATUS_PLANNING),
        TabRow(row=14, name=malformed_name, campaign_id="",
              required_vars=("firstName",), status=STATUS_PLANNING),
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
    check("settings forces plain text, the confirmed tracking spelling, ESP matching on "
          "(adopted mailbox-fleet plan), the out-of-office auto-restart (2026-10-08) and "
          "Smartlead's AI categorising Out Of Office (2026-10-10)",
          cfg["settings"], {"send_as_plain_text": True,
                            "track_settings": ["DONT_EMAIL_OPEN", "DONT_LINK_CLICK"],
                            "enable_ai_esp_matching": True,
                            "out_of_office_detection_settings": {
                                "ignoreOOOasReply": False, "autoCategorizeOOO": False,
                                "autoReactivateOOO": True},
                            "ai_categorisation_options": [6],
                            "follow_up_percentage": 30})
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
    for dangerous in ("add_lead", "assign_accounts", "_set_status"):
        check(f"FakeSmartlead has no {dangerous}", hasattr(fsl, dangerous), False)
    # `activate` exists only for `resequence` (2026-10-09) and refuses
    # anything but pause -> edit -> start on an ALREADY active campaign.
    guard_fake = FakeSmartlead({"campaigns": [
        {"campaign": {"id": "g-draft", "name": "g/draft", "status": "DRAFTED"}, "sequences": []},
        {"campaign": {"id": "g-paused", "name": "g/paused", "status": "PAUSED"}, "sequences": []},
        {"campaign": {"id": "g-active", "name": "g/active", "status": "ACTIVE"}, "sequences": []}]})
    for cid_, edit_ in (("g-draft", lambda: None), ("g-paused", lambda: None), ("g-active", None)):
        try:
            guard_fake.activate(cid_, apply_change=edit_)
            refused_ = False
        except AssertionError:
            refused_ = True
        check(f"FakeSmartlead.activate refuses {cid_} (edit given: {edit_ is not None}): "
              f"never starts a campaign", refused_, True)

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
    dup_row = TabRow(60, dup_name, "", ("firstName",), STATUS_PLANNING)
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
    uniq_row = TabRow(61, uniq_name, "", ("firstName",), STATUS_PLANNING)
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
                  provider_name="smartlead", specs=specs,
                  read_grid=lambda _s: sl_grid)
    check("apply balances", sl_apply_stage.to_dict()["arrived"],
          sl_apply_stage.to_dict()["passed"] + len(sl_apply_stage._stopped))
    check("apply stopped nothing on the clean rows",
          [s.reason for s in sl_apply_stage._stopped], [])
    check("every write lands in the fixture's Smartlead id column K",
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
                  read_grid=lambda _s: sl_grid, provider_name="smartlead", specs=specs)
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
                       read_grid=lambda _s: sl_grid, provider_name="smartlead", specs=specs)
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
    check("no write in this whole run ever touched column B (Status) or C (Instantly id)",
          all(col not in ("B", "C") for _, _, col in sl_cells), True)
    check("every id write landed in column K",
          all(col == "K" for _, _, col in sl_cells), True)

    print("\nreconcile(only=...) (DS-7): a scoped run touches only the "
          "named rows, repeatable on the CLI as --only NAME --only NAME2")
    only_fake = FakeSmartlead(workspace_json)
    only_names = (sl_all_rows[0].name, sl_all_rows[2].name)  # rows 2 and 4
    only_run = reconcile(only_fake, sl_grid, apply=False, sheet_id="fake",
                         read_grid=lambda _s: sl_grid, provider_name="smartlead",
                         specs=specs, only=only_names)
    check("only the 2 named rows survive table_rows' narrowing",
          sorted(r.name for r in only_run.rows), sorted(only_names))
    check("a plain run (no only=) sees every row instead",
          len(sl_run.rows) > len(only_run.rows), True)
    check("every stage still balances on the scoped run", only_run.ledger.balanced(), True)
    check("the orphan sweep is unaffected by --only: the scoped run reports the SAME "
          "orphans as the plain run (0), never every row outside the --only scope "
          "(the bug: tab_ids used to come only from the narrowed run.rows)",
          (sorted(o['id'] for o in only_run.orphans), sorted(o['id'] for o in sl_run.orphans)),
          ([], []))
    check("a NAMED row (inside --only) never shows up as its own orphan either",
          all(o['id'] not in {sl_run.rows[0].campaign_id, sl_run.rows[2].campaign_id}
             for o in only_run.orphans),
          True)

    print("\napply_actions (smartlead): a per-lead copy row (DS-7, the 4 "
          "sales magnet campaigns) gets the live sender pool assigned at "
          "create, since it has no later WP13 sender pass the way a "
          "fresh content/podcast row does")
    pl_name = "sales/Leasing/L4/C-suite/11-250/magnet"
    pl_row = TabRow(70, pl_name, "", copy_doc.PER_LEAD_TOKENS, STATUS_PLANNING)
    pl_row.parts, _ = parse_name(pl_name)
    pl_spec = dataclasses.replace(clean_spec, name=pl_name,
                                  required_vars=copy_doc.PER_LEAD_TOKENS)
    check("the synthetic spec actually reads as per-lead copy",
          copy_doc.uses_per_lead_copy(pl_spec), True)
    pl_actions = plan([pl_row], sl_by_id, sl_by_name, provider_name="smartlead")
    check("the per-lead row is a create (no such campaign yet)",
          pl_actions[0].action, "create")
    pl_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    pl_stage = pl_ledger.stage("apply")
    pl_grid = [list(row) for row in sl_grid]
    pl_grid.append([pl_name, "Planning", "", "Property Management", "Third-party PM",
                    "L4", "C-suite", "11-250", "magnet", "subject_1, email_1, email_2, "
                    "email_3", ""])
    from . import referrals as _referrals_for_selftest
    _orig_prod_senders = _referrals_for_selftest.prod_senders
    _referrals_for_selftest.prod_senders = lambda provider: ["a@fleet.com", "b@fleet.com"]
    try:
        apply_actions(fsl, pl_actions, pl_stage, sheet_id="fake",
                      write_cell=lambda *a, **k: None, read_grid=lambda _s: pl_grid,
                      provider_name="smartlead", specs={pl_name: pl_spec})
    finally:
        _referrals_for_selftest.prod_senders = _orig_prod_senders
    pl_creates = [c for c in fsl.calls if c[0] == "create_campaign" and c[1] == pl_name]
    check("create_campaign was called once for the per-lead row", len(pl_creates), 1)
    check("its config carries the live sender pool, not an empty one",
          pl_creates[0][2].get("senders"), ["a@fleet.com", "b@fleet.com"])
    check("apply stopped nothing on the per-lead row",
          [s.reason for s in pl_stage._stopped], [])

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

    incident_header = ["name", "Status", "instantly_id", "niche", "sub-niche", "target_level",
                       "persona", "Employee_range", "use-case", "required vars",
                       "Smartlead id", "channel"]
    incident_grid = [incident_header] + [
        [_incident_name(i), "Planning", "", "Property Management", "Third-party PM", "L2",
         "Manager", "11-250", f"incident-{i:02d}-sl", "firstName", "", "Email"]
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

    incident_sl_col = id_index("smartlead", incident_header)

    def _incident_write(sheet_id, row_number, value, column=ID_COLUMN):
        incident_grid[row_number - 1][incident_sl_col] = value

    incident_pass1 = reconcile(incident_fake, incident_grid, apply=True, sheet_id="fake",
                              write_cell=_incident_write,
                              read_grid=lambda _s: incident_grid, provider_name="smartlead",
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
          [incident_grid[i][incident_sl_col] for i in range(1, 36)],
          [f"incident-{i:02d}" for i in range(1, 36)])
    check("pass 1: orphans stage lists none of the 35 adopted campaigns",
          [o["id"] for o in incident_pass1.orphans], [])

    calls_before_pass2 = len(incident_fake.calls)
    incident_pass2 = reconcile(incident_fake, incident_grid, apply=True, sheet_id="fake",
                              write_cell=_incident_write,
                              read_grid=lambda _s: incident_grid, provider_name="smartlead",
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
        r = TabRow(n, name, "", vars_, STATUS_PLANNING)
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
                  read_grid=lambda _s: _grid_of(v_rows), provider_name="smartlead",
                  specs=v_specs)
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
        sl_dry_grid[r - 1][id_index("smartlead", sl_grid[0])] = v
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
        r = TabRow(n, name, cid, vars_, STATUS_PLANNING)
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

    print("\nLinkedIn rows: the li/ name grammar")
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

    print("\nLinkedIn rows: an email run never sees them (the channel filter)")
    check("no provider this tool reconciles owns the LinkedIn channel",
          CHANNEL_LINKEDIN in PROVIDER_CHANNEL.values(), False)
    li_fixture = Path(__file__).resolve().parent / "fixtures" / "wpl3-campaigns-tab-linkedin.csv"
    li_grid = read_fixture(li_fixture)
    li_rows, li_blanks = tab_rows(li_grid, provider_name="smartlead")
    check("linkedin tab fixture: 15 data rows, 1 blank separator (row 10)",
          (len(li_rows), li_blanks), (15, 1))
    li_by_name = {r.name: r for r in li_rows}
    check("a li/ row reads channel LinkedIn",
          li_by_name["li/mentorship/L4/Owner/no-note"].channel, "LinkedIn")
    check("a blank-channel email row reads as Email via row_channel",
          row_channel(li_by_name["content/Ops/L2/Manager/11-250/content"]), CHANNEL_EMAIL)
    check("the LinkedIn id column (M in this fixture, found by header) is "
          "never read as an email id",
          (_cell(li_grid[3], resolve_layout(li_grid[0]).col("linkedin_id")),
           li_by_name["li/mentorship/L4/Owner/no-note"].campaign_id),
          ("li-row4", ""))

    email_kept, email_excluded = select_channel(li_rows, CHANNEL_EMAIL)
    check("channel filter, Email: keeps exactly the 2 Email rows (14, 15)",
          sorted(r.row for r in email_kept), [14, 15])
    check("channel filter, Email: excludes the 13 LinkedIn rows", len(email_excluded), 13)
    check("excluded entries carry row/name/channel/status, never only a tally",
          set(email_excluded[0].keys()), {"row", "name", "channel", "status"})
    for email_provider in ("instantly", "smartlead"):
        kept, _ = select_channel(li_rows, channel_for(email_provider))
        check(f"{email_provider} channel selection over the linkedin fixture: "
              f"rows 14 and 15 only (protects WP12's 35/35)",
              sorted(r.row for r in kept), [14, 15])

    li_sl_run = reconcile(FakeSmartlead({"campaigns": []}), [list(r) for r in li_grid],
                          apply=False, sheet_id="fake", provider_name="smartlead", specs={})
    check("a smartlead dry run over the linkedin fixture balances",
          li_sl_run.ledger.balanced(), True)
    check("...its 13 LinkedIn rows are excluded before any stage",
          len(li_sl_run.excluded_rows), 13)
    check("...only the 2 Email rows arrive at table",
          li_sl_run.ledger._stages["table"].to_dict()["arrived"], 2)
    check("...no LinkedIn row reaches a plan action",
          [a.row.name for a in li_sl_run.actions if a.row.name.startswith("li/")], [])
    check("...and bad_rows never counts an excluded LinkedIn row as bad",
          len(li_sl_run.rows) - len(li_sl_run.excluded_rows) - len(li_sl_run.actions), 0)

    print("\norphans: a stray li/ campaign in an email workspace is still an orphan")
    orphan_views = [view_from_smartlead(Campaign(id="stray-1",
                                                 name="li/orphan/L2/Manager/no-note",
                                                 status="draft"))]
    orphan_ledger = Ledger(TOOL, vocabulary=VOCABULARY, flag_vocabulary=FLAGS)
    li_orphans, _ = orphans_stage(orphan_ledger.stage("orphans"), orphan_views, set())
    check("a stray li/ campaign not in the tab is reported as an orphan",
          [o["id"] for o in li_orphans], ["stray-1"])

    ok = _selftest_status_and_headers(check) and ok
    ok = _selftest_resequence(check) and ok
    ok = _selftest_row_identity(check) and ok
    return ok


def _grid_of(rows: list[TabRow]) -> list[list[str]]:
    """A `CURRENT_HEADER` grid holding each hand-built row's name and Status
    at its own sheet row number — what the id write-back's re-read sees
    when nobody touched the tab."""
    width = len(CURRENT_HEADER)
    grid = [list(CURRENT_HEADER)] + [[""] * width for _ in range(max(r.row for r in rows) - 1)]
    for r in rows:
        grid[r.row - 1][COL_NAME], grid[r.row - 1][COL_STATUS] = r.name, r.status
    return grid


def _status_grid() -> list[list[str]]:
    """The Status-layout fixture for `_selftest_status_and_headers`, in
    `CURRENT_HEADER` order. Every Archived row is built so that, were the
    Status filter missing, it WOULD reach a write: row 2 would be renamed,
    row 3 adopted by name, row 4 created, row 12 kept. Row 5 is a lane
    separator carrying only a Status value (the live tab's rows 26/31/36)."""
    def row(name, status, k="", vars_="firstName", channel="Email", inst=""):
        cells = [""] * len(CURRENT_HEADER)
        cells[COL_NAME], cells[COL_STATUS], cells[COL_ID] = name, status, inst
        cells[COL_VARS], cells[COL_SMARTLEAD_ID], cells[COL_CHANNEL] = vars_, k, channel
        return cells

    blank = [""] * len(CURRENT_HEADER)
    blank[COL_STATUS] = "Archieved"
    return [
        list(CURRENT_HEADER),
        row("sales/Ops/L3/Head/11-250/arch-rename", "Archieved", k="sl-arch-1"),      # 2
        row("sales/Ops/L3/Head/11-250/arch-adopt", "archived"),                        # 3
        row("sales/Ops/L3/Head/11-250/arch-create", " ARCHIVED "),                     # 4
        blank,                                                                           # 5
        row("sales/Leasing/L2/Manager/11-250/plan-new", "Planning"),                   # 6
        row("sales/Leasing/L3/Head/11-250/live-kept", "Live", k="sl-live-1"),          # 7
        row("sales/Leasing/L1/Agent/11-250/blank-status", ""),                         # 8
        row("sales/Leasing/L1/Agent/11-250/typo-status", "Paused"),                    # 9
        row("sales/Leasing/L2/Manager/11-250/steals-archived-id", "planning",
            k="sl-arch-1"),                                                              # 10
        row("sales/Ops/L3/Head/11-250/arch-three", "Planning"),                        # 11
        row("sales/Ops/L3/Head/11-250/arch-three", "Archieved", k="sl-arch-3"),        # 12
        row("li/podcast/L4/Owner/no-note", "Archieved", channel="LinkedIn"),           # 13
    ]


def _status_workspace() -> dict:
    def triple(cid, name, *, configured):
        campaign = {"id": cid, "name": name, "status": "DRAFTED"}
        accounts = []
        if configured:
            campaign.update({"send_as_plain_text": True,
                             "track_settings": ["DONT_EMAIL_OPEN", "DONT_LINK_CLICK"]})
            accounts = [{"id": "acct-1", "from_email": "rep1@nairon.example",
                         "bcc": [REQUIRED_BCC]}]
        return {"campaign": campaign,
                "sequences": [{"seq_number": 1, "seq_delay_details": {"delay_in_days": 0},
                               "sequence_variants": [{"subject": "Hi {{first_name}}",
                                                      "email_body": "Body {{first_name}}"}]}],
                "email_accounts": accounts}
    return {"campaigns": [
        triple("sl-arch-1", "sales/Ops/L3/Head/11-250/arch-old-name", configured=False),
        triple("sl-arch-2", "sales/Ops/L3/Head/11-250/arch-adopt", configured=False),
        triple("sl-arch-3", "sales/Ops/L3/Head/11-250/arch-three", configured=False),
        triple("sl-live-1", "sales/Leasing/L3/Head/11-250/live-kept", configured=True),
    ]}


def _status_specs() -> dict:
    names = [r[COL_NAME] for r in _status_grid()[1:] if r[COL_NAME]
             and not r[COL_NAME].startswith("li/")]
    text = "\n".join(
        _copy_doc_section(n, tab_row=100 + i, vars_="firstName",
                          steps=[[("Hi {{firstName}}", "Body {{firstName}}")]])
        for i, n in enumerate(dict.fromkeys(names)))
    return copy_doc.parse_text(text)


RESEQ_LINE = "Not a fit? Just reply stop and I won't email again."


def _reseq_fixture(*, with_line_live: dict[str, bool]) -> tuple[list[list[str]], dict, dict]:
    """`(grid, workspace, specs)` for `_selftest_resequence`: four Live rows
    whose copy doc section ends every variant with the opt-out line (Luka
    2026-10-09). The live campaigns carry step and variant ids, like the real
    `GET /campaigns/{id}/sequences`."""
    names = {"sl-active": "sales/Leasing/L4/C-suite/11-250/reseq-active",
             "sl-drafted": "sales/Leasing/L4/C-suite/11-250/reseq-drafted",
             "sl-shape": "sales/Leasing/L4/C-suite/11-250/reseq-shape",
             "sl-same": "sales/Leasing/L4/C-suite/11-250/reseq-same"}
    status = {"sl-active": "ACTIVE", "sl-drafted": "DRAFTED", "sl-shape": "ACTIVE",
              "sl-same": "ACTIVE"}
    base = [[("{{listing_name}}", "Hi {{firstName}},\n\nA.\n\nBest,\nLuka"),
             ("{{listing_name}}", "Hi {{firstName}},\n\nB.\n\nBest,\nLuka")],
            [("", "{{firstName}}, one more.\n\nBest,\nLuka")]]
    doc_steps = [[(subj, body + "\n\n" + RESEQ_LINE) for subj, body in step] for step in base]

    def cells(name, k):
        row = [""] * len(CURRENT_HEADER)
        row[COL_NAME], row[COL_STATUS], row[COL_SMARTLEAD_ID] = name, "Live", k
        row[COL_VARS], row[COL_CHANNEL] = "firstName, listing_name", "Email"
        return row

    grid = [list(CURRENT_HEADER)] + [cells(names[k], k) for k in names]
    text = "\n".join(_copy_doc_section(names[k], tab_row=200 + i, vars_="firstName, listing_name",
                                       steps=doc_steps, delays=[3, 0])
                     for i, k in enumerate(names))
    specs = copy_doc.parse_text(text)

    def triple(k, n):
        # Live text is what Smartlead holds: the variables already renamed.
        live_steps = [[(copy_doc.rename_variables(subj), copy_doc.rename_variables(body))
                       for subj, body in step]
                      for step in (doc_steps if with_line_live.get(k) else base)]
        if k == "sl-shape":
            live_steps = live_steps[:1]    # one step live, two in the doc: a reshape
        seqs = []
        for i, step in enumerate(live_steps):
            entry = {"id": 1000 + 10 * n + i, "seq_number": i + 1,
                     "seq_delay_details": {"delay_in_days": 0 if i == 0 else 3}}
            if len(step) > 1:
                entry["sequence_variants"] = [{"id": 2000 + 10 * n + j, "subject": subj,
                                               "email_body": body}
                                              for j, (subj, body) in enumerate(step)]
            else:
                entry.update(subject=step[0][0], email_body=step[0][1], sequence_variants=None)
            seqs.append(entry)
        return {"campaign": {"id": k, "name": names[k], "status": status[k],
                             "send_as_plain_text": True,
                             "track_settings": ["DONT_EMAIL_OPEN", "DONT_LINK_CLICK"]},
                "sequences": seqs,
                "email_accounts": [{"id": "acct-1", "from_email": "rep1@nairon.example",
                                    "bcc": [REQUIRED_BCC]}]}

    workspace = {"campaigns": [triple(k, n) for n, k in enumerate(names)]}
    return grid, workspace, specs


def _selftest_resequence(check) -> bool:
    """2026-10-09 (Luka: "add opt out line"): a copy-doc TEXT edit reaches a
    campaign that already exists and is live, in place (`resequence`). An
    ACTIVE campaign is paused, edited with every step and variant id, and
    started again; a DRAFTED one is edited without any status write; a
    reshape (step / variant count, delay) is refused; nothing else is
    written; a second pass converges to zero writes."""
    print("\nresequence: the opt-out line reaches live campaigns in place (2026-10-09)")
    grid, workspace, specs = _reseq_fixture(with_line_live={"sl-same": True})
    writes = ("create_campaign", "rename_campaign", "update_campaign", "set_sequence",
              "activate", "pause", "start")

    dry_fake = FakeSmartlead(copy.deepcopy(workspace))
    dry = reconcile(dry_fake, [list(r) for r in grid], provider_name="smartlead", specs=specs)
    acts = {a.campaign_id or a.row.name: a for a in dry.actions}
    check("dry: ACTIVE and DRAFTED text-only diffs plan resequence, the matching one unchanged",
          (acts["sl-active"].action, acts["sl-drafted"].action, acts["sl-same"].action),
          ("resequence", "resequence", "unchanged"))
    shape = acts["sl-shape"]
    check("dry: a different step count stops match:sequence_shape_changed, never resequenced",
          (shape.action, shape.stop), ("stopped", "match:sequence_shape_changed"))
    changes = acts["sl-active"].changes
    check("dry: every change appends exactly the opt-out line to a body (3: two step-1 variants, "
          "step 2), no subject touched",
          [(c["step"], c["variant"], c["field"], c["kind"], c.get("added")) for c in changes],
          [(1, "A", "body", "append", "\n\n" + RESEQ_LINE),
           (1, "B", "body", "append", "\n\n" + RESEQ_LINE),
           (2, "A", "body", "append", "\n\n" + RESEQ_LINE)])
    check("dry: no write of any kind", [c for c in dry_fake.calls if c[0] in writes], [])
    check("dry: the ledger balances", dry.ledger.balanced(), True)

    fake = FakeSmartlead(copy.deepcopy(workspace))
    cells_written: list = []
    run = reconcile(fake, [list(r) for r in grid], apply=True, sheet_id="fake",
                    write_cell=lambda *a, **k: cells_written.append(a),
                    read_grid=lambda _s: grid, provider_name="smartlead", specs=specs)
    calls = [c for c in fake.calls if c[0] in writes or c[0] == "set_sequence_ids"]
    active_calls = [c[:3] if c[0] == "activate" else c[:2] for c in calls if c[1] == "sl-active"]
    check("apply: the ACTIVE campaign is paused, edited, started again, in that order",
          [c[0] for c in active_calls if c[0] != "set_sequence_ids"],
          ["activate", "pause", "set_sequence", "start"])
    check("apply: its edit carries every live step id and variant id",
          next(c[2] for c in calls if c[:2] == ("set_sequence_ids", "sl-active")),
          [(1000, (2000, 2001)), (1001, ())])
    check("apply: the DRAFTED campaign is edited with its ids and never activated",
          ([c[0] for c in calls if c[1] == "sl-drafted"],
           next(c[2] for c in calls if c[:2] == ("set_sequence_ids", "sl-drafted"))),
          (["set_sequence", "set_sequence_ids"], [(1010, (2010, 2011)), (1011, ())]))
    check("apply: the reshaped and the matching campaigns get no write",
          [c for c in calls if c[1] in ("sl-shape", "sl-same")], [])
    check("apply: no create, rename, settings or schedule write, no tab write",
          ([c for c in calls if c[0] in ("create_campaign", "rename_campaign", "update_campaign")],
           cells_written), ([], []))
    after = {cid: fake._campaigns[cid] for cid in ("sl-active", "sl-drafted")}
    check("apply: every step and variant of both now ends 'Best,\\nLuka\\n\\n<the line>'",
          all(v.body.endswith("Best,\nLuka\n\n" + RESEQ_LINE)
              for c in after.values() for st in c.steps for v in st.variants), True)
    reseq = {a.campaign_id: a for a in run.actions if a.action == "resequence"}
    check("apply: status before/after recorded, unchanged (active stays active, draft stays draft)",
          {k: (a.status_before, a.status_after) for k, a in reseq.items()},
          {"sl-active": ("active", "active"), "sl-drafted": ("draft", "draft")})
    check("apply: one reactivation, for the ACTIVE campaign only", fake.reactivations, 1)
    checks = {c["row"]: c["reason"] for c in run.checks}
    check("apply: no edited or matching row reports check:variants_mismatch; the refused "
          "reshape (row 4) still does, so it stays visible",
          sorted(r for r, why in checks.items() if why == "check:variants_mismatch"), [4])
    check("apply: the ledger balances", run.ledger.balanced(), True)

    again = reconcile(fake, [list(r) for r in grid], provider_name="smartlead", specs=specs)
    before_n = len(fake.calls)
    check("pass 2: every row unchanged (the shape row still stops), zero writes",
          (sorted(a.action for a in again.actions),
           [c for c in fake.calls[before_n:] if c[0] in writes]),
          (["stopped", "unchanged", "unchanged", "unchanged"], []))

    def _boom_change():
        raise smartlead.SmartleadError("fake: sequence write refused")
    boom = FakeSmartlead(copy.deepcopy(workspace))
    boom.set_sequence = lambda *a, **k: _boom_change()
    boom_run = reconcile(boom, [list(r) for r in grid], apply=True, sheet_id="fake",
                         write_cell=lambda *a, **k: None, read_grid=lambda _s: grid,
                         provider_name="smartlead", specs=specs)
    apply_stops = sorted(x.reason for x in boom_run.ledger._stages["apply"]._stopped)
    check("a failed edit stops both rows apply:api_error and the ACTIVE campaign is still started",
          (apply_stops == ["apply:api_error", "apply:api_error"],
           [c[0] for c in boom.calls if c[0] in ("pause", "start") and c[1] == "sl-active"]),
          (True, ["pause", "start"]))

    # A live read with no step/variant ids would make Smartlead write NEW
    # sequence rows (leads re-sent / progress lost): refused, nothing written.
    no_ids = copy.deepcopy(workspace)
    for t in no_ids["campaigns"]:
        for s in t["sequences"]:
            s.pop("id", None)
            for v in s.get("sequence_variants") or []:
                v.pop("id", None)
    noid = FakeSmartlead(no_ids)
    noid_run = reconcile(noid, [list(r) for r in grid], apply=True, sheet_id="fake",
                         write_cell=lambda *a, **k: None, read_grid=lambda _s: grid,
                         provider_name="smartlead", specs=specs)
    noid_stops = sorted(x.reason for x in noid_run.ledger._stages["apply"]._stopped)
    check("no live ids: both rows stop apply:verify_failed with no sequence or status write",
          (noid_stops, [c[0] for c in noid.calls if c[0] in writes]),
          (["apply:verify_failed", "apply:verify_failed"], []))
    return True


def _selftest_status_and_headers(check) -> bool:
    """The 2026-09-30 Status column and header-resolved columns: Archived
    rows never reach a write stage and are never orphans; Live and Planning
    rows reconcile alike; a blank or unknown status reads Planning with a
    flag; a reordered header still resolves; the Instantly id write-back
    lands in the `Instantly id` column, never Status. `check` is the
    selftest's own recorder; returns True (failures are recorded there)."""
    print("\nStatus: normalise_status")
    for raw, want in (("Live", (STATUS_LIVE, True)), (" live ", (STATUS_LIVE, True)),
                      ("Planning", (STATUS_PLANNING, True)), ("PLANNING", (STATUS_PLANNING, True)),
                      ("Archived", (STATUS_ARCHIVED, True)), ("Archieved", (STATUS_ARCHIVED, True)),
                      ("archiv", (STATUS_ARCHIVED, True)), (" ARCHIEVED ", (STATUS_ARCHIVED, True)),
                      ("", (STATUS_PLANNING, False)), ("Paused", (STATUS_PLANNING, False)),
                      ("TRUE", (STATUS_PLANNING, False))):
        check(f"normalise_status({raw!r})", normalise_status(raw), want)

    print("\nheaders: resolved by text, never by position")
    check("norm_header: case, trim, space/underscore/hyphen all equal",
          {norm_header(h) for h in ("Smartlead id", "smartlead_id", " Smartlead-ID ",
                                    "SMARTLEAD  ID")}, {"smartlead id"})
    check("the live 2026-09-30 header (Status B, Approach C) resolves every field",
          resolve_layout(CURRENT_HEADER).index,
          {"name": 0, "status": 1, "instantly_id": 3, "required_vars": 10,
           "smartlead_id": 11, "channel": 12, "linkedin_id": 13})
    check("column_letter", [column_letter(i) for i in (0, 1, 2, 10, 25, 26, 27)],
          ["A", "B", "C", "K", "Z", "AA", "AB"])
    try:
        resolve_layout([h for h in CURRENT_HEADER if h != "Status"],
                       required=required_fields("smartlead"))
        check("a missing Status header raises", "no exception", "TabHeaderError")
    except TabHeaderError as e:
        check("a missing Status header raises TabHeaderError naming it", "'Status'" in str(e), True)
    try:
        resolve_layout(list(CURRENT_HEADER) + ["smartlead_id"])
        check("a duplicated known header raises", "no exception", "TabHeaderError")
    except TabHeaderError as e:
        check("a duplicated known header raises TabHeaderError naming both columns",
              "columns L and P" in str(e), True)
    try:
        reconcile(FakeSmartlead({"campaigns": []}),
                  [[h for h in CURRENT_HEADER if h != "channel"]], provider_name="smartlead",
                  specs={})
        check("reconcile refuses a tab with no channel header", "no exception", "TabHeaderError")
    except TabHeaderError:
        check("reconcile refuses a tab with no channel header (LinkedIn rows would read "
              "as Email)", True, True)
    moved = list(CURRENT_HEADER)
    moved[COL_ID], moved[0] = moved[0], moved[COL_ID]   # Instantly id <-> name
    check("id_column/id_index follow a given header",
          (id_column("smartlead", CURRENT_HEADER), id_index("instantly", moved),
           id_column("instantly", moved)), ("L", 0, "A"))
    layout = resolve_layout(CURRENT_HEADER)
    check("a separator row with only a Status value is blank",
          is_blank_row(["", "Archieved"], layout), True)
    check("a row with no name but other cells filled is NOT blank (stops bad_name)",
          is_blank_row(["", "Planning", "", "Property Management"], layout), False)

    print("\nStatus: a smartlead apply against the fake — archived rows never reach "
          "a write stage")
    grid = _status_grid()
    specs = _status_specs()
    fake = FakeSmartlead(_status_workspace())
    cells: list[tuple] = []
    run = reconcile(fake, [list(r) for r in grid], apply=True, sheet_id="fake",
                    write_cell=lambda s, r, v, column: cells.append((r, v, column)),
                    read_grid=lambda _s: grid, provider_name="smartlead", specs=specs)
    check("every stage balances", run.ledger.balanced(), True)
    table = run.ledger._stages["table"]
    table_stops = {s.id.split(":", 1)[0]: s.reason for s in table._stopped}
    check("rows 2/3/4/12 ('Archieved', 'archived', ' ARCHIVED ') stop table:archived",
          sorted(k for k, v in table_stops.items() if v == "table:archived"),
          ["row12", "row2", "row3", "row4"])
    check("the separator row 5 (Status only) is a blank, not a row", run.blanks, 1)
    check("the archived LinkedIn row 13 is excluded by channel, with its status",
          run.excluded_rows, [{"row": 13, "name": "li/podcast/L4/Owner/no-note",
                               "channel": "LinkedIn", "status": STATUS_ARCHIVED}])
    flags = {f.id.split(":", 1)[0]: f.detail for f in table._flags
             if f.reason == "table:status_defaulted"}
    check("blank and unknown statuses are flagged table:status_defaulted with the raw value",
          flags, {"row8": "status '' read as Planning",
                  "row9": "status 'Paused' read as Planning"})
    status_by_row = {r.row: r.status for r in run.rows}
    check("...and read as Planning", (status_by_row[8], status_by_row[9]),
          (STATUS_PLANNING, STATUS_PLANNING))
    archived_ids = ("sl-arch-1", "sl-arch-2", "sl-arch-3")
    write_calls = [c for c in fake.calls
                   if c[0] in ("create_campaign", "rename_campaign", "update_campaign",
                               "set_sequence")]
    check("no write call of any kind names an archived campaign",
          [c for c in write_calls if c[1] in archived_ids], [])
    check("no per-id read of an archived campaign either (never checked)",
          [c for c in fake.calls if c[0] == "campaign" and c[1] in archived_ids], [])
    check("the archived rows' names were never created",
          [c[1] for c in write_calls if c[0] == "create_campaign" and "/arch-" in c[1]
           and not c[1].endswith("arch-three")], [])
    check("no sheet write for an archived row, and every write lands in K",
          (sorted(r for r, _v, _c in cells), {c for _r, _v, c in cells}),
          ([6, 8, 9, 11], {SMARTLEAD_ID_COLUMN}))
    check("Live and Planning rows reconcile alike: 6/8/9/11 created, 7 (Live) unchanged",
          {a.row.row: a.action for a in run.actions},
          {6: "create", 7: "unchanged", 8: "create", 9: "create", 10: "stopped",
           11: "create"})
    row10 = next(a for a in run.actions if a.row.row == 10)
    check("a Planning row carrying an Archived row's id stops match:archived_id",
          row10.stop, "match:archived_id")
    row11 = next(a for a in run.actions if a.row.row == 11)
    check("a Planning row reusing an archived campaign's name creates fresh, never adopts it",
          (row11.action, row11.applied_id not in archived_ids), ("create", True))
    checks = {c["row"]: c for c in run.checks}
    check("check never arrives an archived row", sorted(checks), [6, 7, 8, 9, 10, 11])
    check("the Live row passes check; row 10 is upstream_refused, not judged",
          (checks[7]["reason"], checks[10]["reason"]), ("", "check:upstream_refused"))
    check("check results carry status", (checks[7]["status"], checks[6]["status"]),
          (STATUS_LIVE, STATUS_PLANNING))
    check("orphans exclude every campaign an Archived row declares (sl-arch-1, sl-arch-3); "
          "a same-named campaign an archived row never declared (sl-arch-2) is still reported",
          [o["id"] for o in run.orphans], ["sl-arch-2"])
    check("run.archived_campaigns counts the two kept out of orphans", run.archived_campaigns, 2)
    check("status_counts over the email channel",
          run.status_counts(), {STATUS_LIVE: 1, STATUS_PLANNING: 5, STATUS_ARCHIVED: 4})
    by_status = verdict_by_status(run.checks)
    check("verdict_by_status: Live 1/1 routing and configured",
          (by_status[STATUS_LIVE]["routing"], by_status[STATUS_LIVE]["configured"]["passed"]),
          ({"passed": 1, "total": 1, "reasons": {}}, 1))
    check("verdict_by_status: Planning 5 rows, row 10's refusal counted against routing",
          (by_status[STATUS_PLANNING]["routing"]["total"],
           by_status[STATUS_PLANNING]["routing"]["reasons"]),
          (5, {"check:upstream_refused": 1}))
    check("verdict_by_status with no rows reads 0 of 0",
          verdict_by_status([])[STATUS_LIVE]["routing"], {"passed": 0, "total": 0, "reasons": {}})

    print("\nheaders: a reordered grid reconciles exactly like the canonical one")
    width = len(CURRENT_HEADER)
    order = list(reversed(range(width)))
    reordered = [[(r + [""] * width)[i] for i in order] for r in grid]
    dry_a = reconcile(FakeSmartlead(_status_workspace()), [list(r) for r in grid],
                      provider_name="smartlead", specs=specs)
    dry_b = reconcile(FakeSmartlead(_status_workspace()), reordered,
                      provider_name="smartlead", specs=specs)
    check("same actions row by row",
          {a.row.row: (a.action, a.stop, a.campaign_id) for a in dry_b.actions},
          {a.row.row: (a.action, a.stop, a.campaign_id) for a in dry_a.actions})
    check("same check verdicts", [(c["row"], c["reason"]) for c in dry_b.checks],
          [(c["row"], c["reason"]) for c in dry_a.checks])
    check("same table stops and flags",
          ([(s.id, s.reason) for s in dry_b.ledger._stages["table"]._stopped],
           [(f.id, f.reason) for f in dry_b.ledger._stages["table"]._flags]),
          ([(s.id, s.reason) for s in dry_a.ledger._stages["table"]._stopped],
           [(f.id, f.reason) for f in dry_a.ledger._stages["table"]._flags]))
    check("the id letter follows the header when the columns are reversed",
          (dry_a.id_letter, dry_b.id_letter),
          (SMARTLEAD_ID_COLUMN, column_letter(width - 1 - COL_SMARTLEAD_ID)))

    print("\nheaders: the Instantly id write-back targets the 'Instantly id' column, "
          "never Status")
    inst_name = "sales/Leasing/L2/Manager/11-250/speed-to-lead"
    inst_row = [""] * len(CURRENT_HEADER)
    inst_row[COL_NAME], inst_row[COL_STATUS] = inst_name, "Planning"
    inst_row[COL_VARS], inst_row[COL_CHANNEL] = "firstName", "Email"
    inst_grid = [list(CURRENT_HEADER), inst_row]
    inst_cells: list[tuple] = []
    inst_run = reconcile(FakeInstantly([_fixture_campaign("c-adopt", inst_name)]),
                         [list(r) for r in inst_grid], apply=True, sheet_id="fake",
                         write_cell=lambda s, r, v, column: inst_cells.append((r, v, column)),
                         read_grid=lambda _s: inst_grid, provider_name="instantly")
    check("instantly adopt writes the id into D (the Instantly id header), not B (Status)",
          inst_cells, [(2, "c-adopt", "D")])
    check("...and the resolved letter is reported", inst_run.id_letter, "D")
    swapped_header = list(CURRENT_HEADER)
    swapped_header[COL_ID], swapped_header[5] = swapped_header[5], swapped_header[COL_ID]
    swapped_row = list(inst_grid[1])
    swapped_row[COL_ID], swapped_row[5] = swapped_row[5], swapped_row[COL_ID]
    swapped_cells: list[tuple] = []
    reconcile(FakeInstantly([_fixture_campaign("c-adopt", inst_name)]),
              [swapped_header, swapped_row], apply=True, sheet_id="fake",
              write_cell=lambda s, r, v, column: swapped_cells.append((r, v, column)),
              read_grid=lambda _s: [swapped_header, swapped_row], provider_name="instantly")
    check("with 'Instantly id' swapped into F, the write-back follows it to F",
          swapped_cells, [(2, "c-adopt", "F")])
    check("no write in either run ever targeted the Status column",
          [c for c in inst_cells + swapped_cells if c[2] == "B"], [])
    return True


def _selftest_row_identity(check) -> bool:
    """2026-10-04: a human sorts the tab between this run's read and an id
    write-back. The write must find its row by NAME (and its column by
    header) in a fresh read, or stop with the campaign id in hand — never
    write into the row number captured at the start of the run."""
    print("\nrow identity: the tab changes between the read and the id write-back")
    a, b, c = (f"sales/Leasing/L2/Manager/11-250/sort-{x}" for x in "abc")
    specs = copy_doc.parse_text("\n".join(
        _copy_doc_section(n, tab_row=200 + i, vars_="firstName",
                          steps=[[("Hi {{firstName}}", "Body {{firstName}}")]])
        for i, n in enumerate((a, b, c))))

    def row(name, status="Planning"):
        cells = [""] * len(CURRENT_HEADER)
        cells[COL_NAME], cells[COL_STATUS] = name, status
        cells[COL_VARS], cells[COL_CHANNEL] = "firstName", "Email"
        return cells

    start = [list(CURRENT_HEADER), row(a), row(b), row(c)]       # a at 2, b at 3, c at 4

    def apply_against(fresh):
        """Apply over `start`; every re-read before a write returns `fresh`."""
        fake = FakeSmartlead({"campaigns": []})
        writes: list[tuple] = []
        run = reconcile(fake, [list(r) for r in start], apply=True, sheet_id="fake",
                        write_cell=lambda s, r, v, column: writes.append((r, v, column)),
                        read_grid=lambda _s: fresh, provider_name="smartlead", specs=specs)
        layout = resolve_layout(fresh[0])
        by_name = {fake._campaigns[v].name: (r, column) for r, v, column in writes}
        landed_on_own_name = all(layout.cell(fresh[r - 1], "name") == fake._campaigns[v].name
                                 for r, v, _col in writes)
        stops = {s.id.split(":", 1)[1]: (s.reason, s.detail)
                 for s in run.ledger._stages["apply"]._stopped}
        return run, writes, by_name, landed_on_own_name, stops, layout

    sorted_grid = [list(CURRENT_HEADER), row(c), row(b), row(a)]  # a now at 4, c at 2
    run, writes, by_name, own, stops, layout = apply_against(sorted_grid)
    check("sorted: every stage balances", run.ledger.balanced(), True)
    check("sorted: apply stops nothing", stops, {})
    check("sorted: each id follows its row's name, not the start-of-run row number",
          {n: r for n, (r, _col) in by_name.items()}, {a: 4, b: 3, c: 2})
    check("sorted: every id sits on the row whose name is its campaign's", own, True)
    check("sorted: every write lands in the Smartlead id column, none in Status",
          ({col for _r, _v, col in writes}, layout.letter("status")),
          ({SMARTLEAD_ID_COLUMN}, "B"))

    swapped = [list(r) for r in sorted_grid]
    for r in swapped:
        r[COL_STATUS], r[COL_SMARTLEAD_ID] = r[COL_SMARTLEAD_ID], r[COL_STATUS]
    run, writes, by_name, own, stops, layout = apply_against(swapped)
    check("sorted AND Status/Smartlead id swapped: the writes follow the fresh header to B",
          {col for _r, _v, col in writes}, {"B"})
    check("...never into L, which now holds Status",
          (layout.letter("status"), [w for w in writes if w[2] == layout.letter("status")]),
          (SMARTLEAD_ID_COLUMN, []))
    check("...and each id still sits on its own name's row", own, True)

    renamed = [list(CURRENT_HEADER), row(a), row(c), row(b + "-renamed")]
    run, writes, by_name, own, stops, _layout = apply_against(renamed)
    b_id = next((u["id"] for u in run.unwritten), "<none>")
    b_reason, b_detail = stops.get(b, ("", ""))
    check("name gone: that row stops apply:row_moved_not_found", b_reason,
          "apply:row_moved_not_found")
    check("...its detail carries the created campaign id, to paste by hand",
          b_id in b_detail and "paste it by hand" in b_detail, True)
    check("...nothing was written for it", [w for w in writes if w[1] == b_id], [])
    check("...run.unwritten (the report's ids_not_written) lists it",
          [(u["row"], u["name"], u["reason"]) for u in run.unwritten],
          [(3, b, "apply:row_moved_not_found")])
    check("...the other rows still land on their own names (c moved up to 3)",
          ({n: r for n, (r, _col) in by_name.items()}, own), ({a: 2, c: 3}, True))
    check("...the ledger still balances", run.ledger.balanced(), True)
    check("...the unwritten campaign is reported as an orphan, not lost",
          [o["id"] for o in run.orphans], [b_id])

    duplicated = [list(CURRENT_HEADER), row(a), row(b), row(c), row(a)]
    run, writes, by_name, own, stops, _layout = apply_against(duplicated)
    a_id = next((u["id"] for u in run.unwritten), "<none>")
    a_reason, a_detail = stops.get(a, ("", ""))
    check("name on two rows: that row stops apply:row_ambiguous", a_reason,
          "apply:row_ambiguous")
    check("...nothing was written for it, and the detail names its id",
          ([w for w in writes if w[1] == a_id], a_id in a_detail), ([], True))
    check("...the others are written", sorted(by_name), [b, c])
    check("...the ledger still balances", run.ledger.balanced(), True)

    beside_archived = [list(CURRENT_HEADER), row(a, "Archieved"), row(c), row(b), row(a)]
    run, writes, by_name, own, stops, _layout = apply_against(beside_archived)
    check("an Archived row sharing the name is never a candidate: a lands on row 5",
          (stops, by_name.get(a, (None,))[0]), ({}, 5))

    print("\nrow identity: an Instantly adopt follows its row too")
    inst_cells: list[tuple] = []
    inst_start = [list(CURRENT_HEADER), row(a)]
    reconcile(FakeInstantly([_fixture_campaign("c-adopt", a)]), inst_start, apply=True,
              sheet_id="fake",
              write_cell=lambda s, r, v, column: inst_cells.append((r, v, column)),
              read_grid=lambda _s: [list(CURRENT_HEADER), row(c), row(b), row(a)],
              provider_name="instantly")
    check("instantly adopt writes row 4 (where its name now is), column D",
          inst_cells, [(4, "c-adopt", "D")])
    return True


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
    p.add_argument("--provider", choices=("instantly", "smartlead"),
                   default=resolved_provider_name(),
                   help="sending provider (default: SENDING_PROVIDER, else instantly)")
    p.add_argument("--copy-doc", default=copy_doc.COPY_DOC,
                   help=f"the copy doc campaigns are built from (default: {copy_doc.COPY_DOC})")
    p.add_argument("--variant-policy", choices=("all", "first-only", "refuse"), default="all",
                   help="smartlead only: write every variant of a multi-variant step "
                        "(default — decisions.md 2026-09-15 23:40: copy stays verbatim), "
                        "keep variant 1 and flag the rest as dropped, or refuse the row "
                        "at the copy stage (kept for history)")
    p.add_argument("--content-copy", choices=("doc", "placeholder"), default="doc",
                   help="smartlead only: use the doc's content-lane copy as written "
                        "(default), or force the COPY PENDING placeholder regardless")
    p.add_argument("--only", action="append", default=None, metavar="NAME",
                   help="DS-7: scope this run to exact tab row name(s) only (repeatable); "
                        "every other row is left untouched and unreported")
    p.add_argument("--rename-b-header", action="store_true",
                   help="with --apply: rename the Instantly id column's header (found by "
                        "header text, D1 on 2026-09-30) to 'instantly_id' (default: off; "
                        "every run prints the current header instead)")
    p.add_argument("--routing-only", action="store_true",
                   help="exit code reflects only the ROUTING verdict (35 tab rows = "
                        "35 correctly named campaigns with matching copy) — a bare "
                        "check:not_configured never fails it. For the e2e test; the "
                        "default exit code still reflects the CONFIGURED verdict")
    args = p.parse_args(argv)

    if args.selftest:
        ok = selftest()
        print("\nSELFTEST " + ("PASSED" if ok else "FAILED"))
        return 0 if ok else 1

    provider_name = args.provider
    specs: dict = {}
    copy_doc_errors: dict[str, str] = {}
    if provider_name == "smartlead":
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

    # Every column from the header row; a missing required header stops the
    # run here, before any read of a row or any write (2026-09-30).
    try:
        layout = resolve_layout(grid[0] if grid else [],
                                required=required_fields(provider_name))
    except TabHeaderError as e:
        print(f"refusing to run: {e}", file=sys.stderr)
        return 2
    print(f"columns resolved from the header: {provider_name} id = "
          f"{layout.letter(_id_field(provider_name))}, Status = {layout.letter('status')}, "
          f"channel = {layout.letter('channel')}", file=sys.stderr)

    if layout.has("instantly_id"):
        inst_letter = layout.letter("instantly_id")
        inst_header = grid[0][layout.col("instantly_id")]
        print(f"column {inst_letter}1 (instantly id header) is currently {inst_header!r}",
              file=sys.stderr)
        # `--rename-b-header` keeps its historical name; it targets whichever
        # column the header says holds the Instantly id (D on 2026-09-30),
        # never a fixed letter.
        if args.rename_b_header and args.apply and inst_header != INSTANTLY_ID_HEADER:
            write_id_cell(args.sheet, 1, INSTANTLY_ID_HEADER, column=inst_letter)
            print(f"renamed column {inst_letter}1 to {INSTANTLY_ID_HEADER!r}", file=sys.stderr)
    elif args.rename_b_header:
        print("--rename-b-header: the tab has no Instantly id column; nothing renamed",
              file=sys.stderr)

    run = reconcile(provider, grid, apply=args.apply, sheet_id=args.sheet,
                    log=lambda m: print(m, file=sys.stderr),
                    provider_name=provider_name, specs=specs,
                    variant_policy=args.variant_policy, content_copy=args.content_copy,
                    copy_doc_errors=copy_doc_errors, only=tuple(args.only or ()))

    _print_run(run.actions, run.checks, run.orphans, run.ignored,
               archived_rows=run.archived_rows, archived_campaigns=run.archived_campaigns)
    print("\n" + run.ledger.render())
    if run.unwritten:
        print(f"\nIDS NOT WRITTEN to the tab ({len(run.unwritten)}), paste by hand:",
              file=sys.stderr)
        for u in run.unwritten:
            print(f"  {u['id']}  {u['name']}  ({u['reason']}: {u['detail']})", file=sys.stderr)

    verdict = routing_verdict(run.checks)
    by_status = verdict_by_status(run.checks)
    extra = {
        "provider": provider_name,
        "id_column": run.id_letter,
        "sheet": {"id": args.sheet, "tab": TAB, "rows": len(run.rows),
                  "blank_rows": run.blanks,
                  # `run.rows` is every non-blank row BEFORE the channel
                  # filter (`reconcile`'s own docstring); `run.excluded_rows`
                  # is the other-channel pile that filter set aside (the
                  # LinkedIn rows). Subtracting it keeps a healthy row of
                  # the other channel from counting as "bad" (WPL3 review
                  # fix, 2026-09-17) — those rows are reported, correctly,
                  # in `extra["excluded_rows"]` below. Archived rows are
                  # likewise not bad: they stop `table:archived` on purpose
                  # and are listed in `extra["archived_rows"]`.
                  "bad_rows": (len(run.rows) - len(run.excluded_rows) - len(run.actions)
                               - len(run.archived_rows))},
        "status_counts": run.status_counts(),
        # `tab_id` is what the id column holds (after an apply, what it now
        # holds); `resolved_id` is the campaign this row already IS — null on
        # a create, even when the tab still carries a shared id it is losing.
        "plan": [{"row": a.row.row, "name": a.row.name, "action": a.action,
                  "tab_id": a.effective_id or None, "resolved_id": a.campaign_id,
                  "current_name": a.current_name, "instantly_id": a.row.instantly_id,
                  "source_row": a.source_row, "source_id": a.source_id,
                  "source_why": a.source_why, "stop": a.stop, "detail": a.detail,
                  "status": a.row.status, "required_vars": list(a.row.required_vars)}
                 for a in run.actions],
        # 2026-10-09: every in-place copy edit, its text changes and the
        # campaign status before and after (an ACTIVE one is paused and
        # started again around the edit; nothing else changes status).
        "resequence": [{"row": a.row.row, "name": a.row.name, "id": a.campaign_id,
                        "status_before": a.status_before, "status_after": a.status_after,
                        "changes": a.changes}
                       for a in run.actions if a.action == "resequence"],
        "archived_rows": run.archived_rows,
        "archived_campaigns": run.archived_campaigns,
        "copy": [{"row": a.row.row, "name": a.row.name, "stop": a.stop, "detail": a.detail}
                 for a in run.actions if a.stop and a.stop.startswith("copy:")],
        "incomplete": run.incomplete,
        # Campaigns that exist in the provider but whose id never reached
        # the tab this run (row moved/ambiguous at write time, or the write
        # failed): each one is {row, name, id, reason, detail}, for a human
        # to paste by hand. The next run also adopts them back by name.
        "ids_not_written": run.unwritten,
        "check": run.checks,
        "orphans": run.orphans,
        "ignored_campaigns": run.ignored,
        "channel": channel_for(provider_name),
        "excluded_rows": run.excluded_rows,
        # Two verdicts, not one (2026-09-16) — see `routing_verdict`'s
        # docstring. `routing` is "35 tab rows = 35 correctly named
        # campaigns with matching copy"; `configured` additionally
        # requires senders/BCC/plain text and is the harder bar
        # `run.failed_checks` always used.
        "routing": verdict["routing"],
        "configured": verdict["configured"],
        # The same two verdicts per Status. Only Live rows route leads, so
        # `cutover.py` reads `by_status["Live"]` as the email go condition
        # and reports Planning beside it.
        "by_status": by_status,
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
    counts = extra["status_counts"]
    print("by status: " + "; ".join(
        f"{s} {counts[s]} (routing {by_status[s]['routing']['passed']}/"
        f"{by_status[s]['routing']['total']}, configured "
        f"{by_status[s]['configured']['passed']}/{by_status[s]['configured']['total']})"
        for s in (STATUS_LIVE, STATUS_PLANNING))
        + f"; {STATUS_ARCHIVED} {counts[STATUS_ARCHIVED]} skipped", file=sys.stderr)
    if not report["balanced"]:
        print("\nLEDGER DID NOT BALANCE", file=sys.stderr)
    return verdict_exit_code(verdict, routing_only=args.routing_only,
                             balanced=report["balanced"])


if __name__ == "__main__":
    sys.exit(main())
