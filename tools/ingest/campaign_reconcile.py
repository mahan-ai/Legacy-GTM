"""
Campaign reconcile — make Instantly match the Campaigns tab of the Outreach
Planner, and fail loudly while it doesn't.

**The tab is the routing table and the authority** (decisions.md, 2026-09-15):
every non-blank row of `Campaigns` is exactly one Instantly campaign carrying
the exact tab name. The planner routes a person by naming a row; dispatch
pushes into the id in column B. If a row has no id, or two rows share one, or
the campaign behind an id is called something else, routing is a guess — and
a guess in this system sends the wrong copy to a real person.

So this module is two things at once, deliberately:

    a reconciler   `--apply` renames and creates until Instantly matches
    the routing e2e test   the `check` stage runs on every run, dry or apply,
                           and a non-empty check means exit 1

Five stages, each a ledger (`context/process/e2e-tests.md` §4):

    table    every non-blank tab row -> a parsed row, or a name grammar stop
    match    one action per row, in tab order: unchanged / rename / adopt /
             create. Tab order matters: the FIRST row carrying a shared id
             keeps it, later rows are created as clones of it
    apply    `--apply` only: the writes, each verified by reading the
             campaign back (`instantly_setup._verify_patch`) — a field
             Instantly 2xx'd but silently never applied is a stop, not a pass
    check    the outcome test: every row is exactly one correctly named,
             configured campaign. Dry runs it against CURRENT Instantly, so
             a dry run reports exactly what an apply would fix
    orphans  every Instantly campaign whose name looks like a tab name but
             isn't in the tab. Reported, never deleted — this tool has no
             delete path at all

Nothing here changes a campaign's `status`. Renames go through
`InstantlyProvider.rename_campaign` (never `update_campaign`, which by
convention never carries a `name` key — renaming is not configuring); this
is the one sanctioned name write in the repo, and its body is exactly
`{"name": ...}`. `rename_campaign` also absorbs Instantly's pause-on-any-
PATCH behaviour on its own — see `InstantlyProvider._patch_and_recover` in
`instantly.py` — so a rename that pauses an Active campaign is repaired at
the client, not here.

Column J (`live`) is never written. Flipping a row live stays a human act
after `preflight.py` passes (`06-instantly-dispatch.md`, node 1).

    python3 -m tools.ingest.campaign_reconcile                # dry run (default)
    python3 -m tools.ingest.campaign_reconcile --apply        # the only thing that writes
    python3 -m tools.ingest.campaign_reconcile --selftest     # fixtures only, no network, no sheet
    python3 -m tools.ingest.campaign_reconcile --label dry-1  # its own run report

Secrets come from `.env`:

    set -a && . ./.env && set +a && python3 -m tools.ingest.campaign_reconcile

Run report: `tools/ingest/runs/<date>-campaign-reconcile[-<label>][-apply].json`.
Exit 0 only when the check stage is empty — the command IS the test.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .dispatch import REQUIRED_BCC
from .instantly import InstantlyProvider
# Private on purpose in `instantly_setup`, imported here on purpose: the delay
# pattern and the read-back verification are invariants of the workspace, not
# of that script. Two copies would be two things to keep in step.
from .instantly_setup import _replace_delays, _verify_patch, target_delays
from .ledger import Ledger
from .report import now_iso, runs_dir, write_report

TOOL = "campaign_reconcile"

# ─────────────────────────────────────────────────────────────── the tab

SHEET_ID = "1kQGmoW1n1RA4n_nzf9867MzVTI272-hhx_TMU48no90"
TAB = "Campaigns"
TAB_RANGE = f"'{TAB}'!A1:L200"
GSHEETS = os.path.expanduser("~/bin/gsheets")

# Column letters, because the write-back targets one cell by name. B is the
# only column this tool ever writes; J (`live`) is a human decision.
ID_COLUMN = "B"

# Header order, verified live 2026-09-15. Read by position, not by header
# text: the Sheets API truncates trailing empty cells, so a row can be 8
# cells long and still be complete.
COL_NAME, COL_ID, COL_NICHE, COL_SUBNICHE = 0, 1, 2, 3
COL_LEVEL, COL_PERSONA, COL_SIZE, COL_USECASE = 4, 5, 6, 7
COL_VARS, COL_LIVE = 8, 9


# ─────────────────────────────────────────────────────────── the vocabulary

# Closed, per-stage, and local to this module: `reasons.py` is the
# ingest/dispatch station vocabulary — different stages, different tool.
VOCABULARY: dict[str, frozenset] = {
    "table": frozenset({"table:bad_name", "table:duplicate_name"}),
    "match": frozenset({"match:id_not_found", "match:no_source"}),
    "apply": frozenset({"apply:api_error", "apply:verify_failed",
                        "apply:sheet_write_failed"}),
    "check": frozenset({"check:missing_id", "check:shared_id",
                        "check:name_mismatch", "check:copy_pending",
                        "check:vars_missing", "check:not_configured"}),
    "orphans": frozenset({"orphans:not_in_tab"}),
}


# ──────────────────────────────────────────────────────────── name grammar

APPROACHES = ("sales", "podcast", "mentorship", "content")
FUNCTIONS = ("Ops", "Leasing", "Maintenance")
LEVELS = ("L1", "L2", "L3", "L4")
SIZE_RE = re.compile(r"^\d+-\d+$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
VAR_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")


@dataclass(frozen=True)
class Name:
    """A tab name taken apart. `function` is None on the 5-token form — the
    L4 owner rows, where there is no department to address."""
    approach: str
    function: str | None
    level: str
    persona: str
    size: str
    use_case: str


def parse_name(name: str) -> tuple[Name | None, str]:
    """`(Name, "")` or `(None, why)`. The grammar is
    `approach/[function/]level/persona/size/use-case` — 6 tokens, or 5 when
    the row has no function. Strict on purpose: a name that doesn't parse
    cannot be matched to a campaign, cloned from a sibling, or routed to, so
    it stops at the door rather than half-working downstream."""
    raw = (name or "").strip()
    if not raw:
        return None, "empty name"
    tokens = raw.split("/")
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
    cell an adopted or created id is written back into."""
    row: int
    name: str
    campaign_id: str
    required_vars: tuple[str, ...]
    live: str
    parts: Name | None = None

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


def tab_rows(grid: list[list[str]]) -> tuple[list[TabRow], int]:
    """`(rows, blank_row_count)` from a raw cell grid whose first row is the
    header. Blank rows are the tab's lane separators and are not rows — they
    never arrive anywhere, so they can never go missing either."""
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
            campaign_id=_cell(cells, COL_ID),
            required_vars=_split_vars(_cell(cells, COL_VARS)),
            live=_cell(cells, COL_LIVE),
        ))
    return rows, blanks


def tab_campaign_ids(rows: list[TabRow]) -> dict[str, str]:
    """`{instantly id: tab name}`, in tab order, first row wins a shared id.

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


def write_id_cell(sheet_id: str, row_number: int, value: str) -> None:
    """Write one campaign id into column B of one row. A single-cell range on
    purpose: column J (`live`) cannot be inside it, so no write here can flip
    a campaign live by accident."""
    rng = f"'{TAB}'!{ID_COLUMN}{row_number}"
    _run([GSHEETS, "update", sheet_id, rng, json.dumps([[value]])])


# ──────────────────────────────────────────────────────────── stage: table

def table_stage(stage, rows: list[TabRow]) -> list[TabRow]:
    """Every non-blank row arrives; a row survives with a parsed name and a
    name no earlier row already used."""
    stage.arrive(rows)
    survivors: list[TabRow] = []
    first_seen: dict[str, int] = {}
    for row in rows:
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


# ──────────────────────────────────────────────────────────── stage: match

@dataclass
class Action:
    """What this run decided about one tab row, and why."""
    row: TabRow
    action: str                      # unchanged | rename | adopt | create | stopped
    campaign_id: str | None = None   # the campaign this row already resolves to
    current_name: str | None = None  # what Instantly calls it today
    source_id: str | None = None     # the campaign a `create` is cloned from
    source_row: int | None = None
    source_why: str = ""
    stop: str | None = None          # match:id_not_found | match:no_source
    detail: str = ""
    applied_id: str | None = None    # the id an apply actually produced

    @property
    def effective_id(self) -> str:
        """The id the TAB holds after this run — the tab's own cell, unless
        the apply wrote one back.

        Deliberately not `self.campaign_id`: an `adopt` row has found its
        campaign but column B is still empty, and dispatch routes on column
        B. Until the id is written the row does not route, so a dry run must
        report it as `check:missing_id` — what the apply would fix.
        """
        return self.applied_id or self.row.campaign_id or ""


def _find_source(row: TabRow, resolved: list[Action]) -> tuple[Action | None, str]:
    """Which existing campaign a new one is cloned from, by approach:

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


def plan(rows: list[TabRow], by_id: dict[str, dict],
         by_name: dict[str, dict]) -> list[Action]:
    """One action per surviving row, in tab order. Pure — no client, no
    sheet — so the selftest exercises the whole decision.

    Two passes, because a clone source has to be a campaign that really
    exists: pass one resolves every row that already points at a campaign,
    pass two hands each remaining row a source from those.

    An id written in column B always beats a name match: the id is a human
    statement, adoption is an inference. So a campaign some other row
    declares is never adopted out from under it, whatever the tab order.
    """
    actions: list[Action] = []
    claimed: dict[str, TabRow] = {}
    declared = {row.campaign_id for row in rows if row.campaign_id}

    for row in rows:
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
                if existing is not None and existing.get("id") not in declared \
                        and existing.get("id") not in claimed:
                    claimed[existing["id"]] = row
                    actions.append(Action(row, "adopt", campaign_id=existing["id"],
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
            current = campaign.get("name") or ""
            if current == row.name:
                actions.append(Action(row, "unchanged", campaign_id=cid, current_name=current))
            else:
                actions.append(Action(row, "rename", campaign_id=cid, current_name=current))
            continue
        found = by_name.get(row.name)
        if (found and found.get("id") and found["id"] not in claimed
                and found["id"] not in declared):
            # The id was lost, not the campaign — adopt it back into the tab
            # rather than creating a duplicate. This is also how a create
            # whose sheet write-back failed heals itself on the next run.
            claimed[found["id"]] = row
            actions.append(Action(row, "adopt", campaign_id=found["id"], current_name=row.name))
        else:
            actions.append(Action(row, "create"))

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
    action or stops with a reason."""
    stage.arrive([a.row for a in actions])
    for a in actions:
        if a.stop:
            stage.stop(a.row, a.stop, a.detail)
        else:
            stage.pass_on(a.row)
    return [a for a in actions if not a.stop]


# ──────────────────────────────────────────────────────────── stage: apply

# Copied onto a clone, in this order. `status` is absent and must stay absent:
# a created campaign is a draft until a human activates it.
CLONED_FIELDS = (
    "campaign_schedule", "email_gap", "random_wait_max", "text_only",
    "email_list", "daily_limit", "stop_on_reply", "stop_on_auto_reply",
    "link_tracking", "open_tracking", "insert_unsubscribe_header",
    "bcc_list", "match_lead_esp",
)

COPY_PENDING = "COPY PENDING"
PLACEHOLDER_BODY = (
    "<div>COPY PENDING — content-lane copy is not approved yet; "
    "see context/strategy/content-campaign-copy-draft.md</div>"
)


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


def build_create_body(name: str, source: dict, *, placeholder: bool) -> dict:
    """The POST body for a clone: the tab name plus the source's sending
    configuration. Delays are normalized to `[3, 5, 0]`-shape on the way out
    (`instantly_setup.target_delays`) so a clone can never inherit the
    `[0, 3, 5]` bug that sent two steps twenty minutes apart."""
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


def apply_actions(provider: InstantlyProvider | None = None,
                  actions: list[Action] | None = None, stage=None, *,
                  sheet_id: str = SHEET_ID, write_cell=write_id_cell,
                  log=None, client: InstantlyProvider | None = None) -> None:
    """The only thing that writes. Rows that need no write (`unchanged`)
    never arrive — this stage's population is exactly the work.

    Order for a create is POST, verify, then the sheet write-back. If the
    write-back fails the campaign exists but the tab doesn't know it: the
    next run sees a row with no id and a campaign with its exact name, and
    adopts it. The duplicate this would otherwise create is what the `adopt`
    action exists to prevent.

    `client=` is a deprecated alias for `provider=`, kept for one wave
    (WP10 §2.9).
    """
    provider = provider if provider is not None else client
    if getattr(provider, "dry_run", False):
        # Renames and creates go through `_request` directly, which does not
        # honour the client's dry-run flag. Refuse rather than half-apply.
        raise RuntimeError("apply_actions needs a live client; this one is dry_run")
    todo = [a for a in actions if a.action in ("rename", "adopt", "create")]
    stage.arrive([a.row for a in todo])
    say = log or (lambda *_: None)

    for a in todo:
        if a.action == "rename":
            # The one sanctioned name write in the repo, through
            # `InstantlyProvider.rename_campaign` — never `update_campaign`,
            # which by convention never carries a `name` key (renaming is not
            # configuring). `rename_campaign` also absorbs Instantly's
            # pause-on-any-PATCH behaviour on its own (dispatch.py's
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
            try:
                write_cell(sheet_id, a.row.row, a.campaign_id)
            except Exception as e:
                stage.stop(a.row, "apply:sheet_write_failed", _error_head(e))
                continue
            a.applied_id = a.campaign_id
            stage.pass_on(a.row)
            say(f"adopted {a.campaign_id} into row {a.row.row}")
            continue

        # create — clone the source's settings under the tab name. RAW read:
        # build_create_body/_verify_created below index the campaign dict
        # field by field (email_list, bcc_list, sequences, ...), so this
        # needs the vendor shape, not the normalised Campaign dataclass.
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
            write_cell(sheet_id, a.row.row, new_id)
        except Exception as e:
            stage.stop(a.row, "apply:sheet_write_failed", _error_head(e))
            continue
        a.applied_id = new_id
        stage.pass_on(a.row)
        say(f"created {new_id} as {a.row.name} (from {a.source_id})")


# ──────────────────────────────────────────────────────────── stage: check

def judge_check(row: TabRow, cid: str, campaign: dict | None,
                shared_with: int | None) -> tuple[str, str]:
    """`(reason, detail)`; `("", "")` passes. First true reason wins, in the
    order a human would debug it: does this row name one campaign, is it the
    right one, and is that campaign fit to send?"""
    if not cid:
        return "check:missing_id", "no Instantly id in column B"
    if shared_with is not None:
        return "check:shared_id", f"{cid} also on row {shared_with}"
    if campaign is None:
        return "check:missing_id", f"id {cid} names no campaign"
    current = campaign.get("name") or ""
    if current != row.name:
        return "check:name_mismatch", f"instantly calls it {current!r}"
    blob = json.dumps(campaign.get("sequences") or [])
    if COPY_PENDING in blob:
        return "check:copy_pending", "sequences still carry the placeholder"
    present = set(VAR_RE.findall(blob))
    missing = [v for v in row.required_vars if v not in present]
    if missing:
        return "check:vars_missing", ",".join(missing)
    problems = []
    bcc = [(e or "").strip().lower() for e in (campaign.get("bcc_list") or [])]
    if REQUIRED_BCC not in bcc:
        problems.append("bcc_list")
    if campaign.get("text_only") is not True:
        problems.append("text_only")
    if not (campaign.get("email_list") or []):
        problems.append("email_list")
    if problems:
        return "check:not_configured", ",".join(problems)
    return "", ""


def check_stage(stage, actions: list[Action], by_id: dict[str, dict]) -> list[dict]:
    """The routing outcome test. Every row that got past `table` arrives —
    including the ones `match` stopped, because a row `match` could not place
    is exactly a row that is not one campaign.

    `by_id` is CURRENT Instantly state: in a dry run that makes the check a
    list of what an apply would fix; after an apply it is the verdict.
    """
    stage.arrive([a.row for a in actions])
    owner: dict[str, int] = {}
    results: list[dict] = []
    for a in actions:
        cid = a.effective_id
        shared_with = None
        if cid:
            first = owner.setdefault(cid, a.row.row)
            if first != a.row.row:
                shared_with = first
        reason, detail = judge_check(a.row, cid, by_id.get(cid) if cid else None, shared_with)
        if reason:
            stage.stop(a.row, reason, detail)
        else:
            stage.pass_on(a.row)
        results.append({"row": a.row.row, "name": a.row.name, "id": cid,
                        "reason": reason, "detail": detail})
    return results


# ────────────────────────────────────────────────────────── stage: orphans

# A `/` alone is not a routing claim: the old niche lists carry a `DONE/`
# status marker ("DONE/ PM company list") and were false orphans on the first
# live dry run (2026-09-15). A lane name starts with one of the four
# approaches, or one of the pre-tab prefixes the ten original campaigns wore.
LANE_FIRST_TOKENS = frozenset({"sales", "podcast", "mentorship", "content",
                               "Ops", "Leasing", "Maintenance", "PM"})


def _looks_like_lane(name: str) -> bool:
    return "/" in name and name.split("/", 1)[0].strip() in LANE_FIRST_TOKENS


def orphans_stage(stage, campaigns: list[dict], tab_ids: set[str]) -> tuple[list[dict], int]:
    """`(orphans, ignored)`. A campaign whose name carries a `/` is claiming
    to be a routing row; if the tab doesn't know its id, one of the two is
    wrong and a person could be routed into it by name alone. Reported,
    never deleted — this tool has no delete path.

    Names without a `/` are the old niche lists (`Dental list`, `3PL list`).
    Not this tool's business; they pass as ignored.
    """
    rows = [f"{c.get('id')}:{c.get('name')}" for c in campaigns]
    stage.arrive(rows)
    orphans: list[dict] = []
    ignored = 0
    for c, rid in zip(campaigns, rows):
        name = c.get("name") or ""
        if _looks_like_lane(name) and c.get("id") not in tab_ids:
            stage.stop(rid, "orphans:not_in_tab", name)
            orphans.append({"id": c.get("id"), "name": name, "status": c.get("status")})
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
    workspace: list[dict] = field(default_factory=list)

    @property
    def failed_checks(self) -> list[dict]:
        return [c for c in self.checks if c["reason"]]


def reconcile(provider, grid: list[list[str]], *, apply: bool = False,
              sheet_id: str = SHEET_ID, write_cell=write_id_cell, log=None) -> Run:
    """table -> match -> [apply] -> check -> orphans, in that order.

    The order is the argument: `check` runs last so that a dry run judges
    CURRENT Instantly (what an apply would fix) and an apply judges the
    state it just produced (the verdict).
    """
    run = Run(ledger=Ledger(TOOL, vocabulary=VOCABULARY))
    run.rows, run.blanks = tab_rows(grid)
    survivors = table_stage(run.ledger.stage("table"), run.rows)

    # RAW reads: judge_check/plan/_verify_created (below and in check_stage)
    # index these dicts field by field — the raw Instantly shape, not the
    # normalised Campaign dataclass.
    workspace = provider.campaigns_raw()
    by_id = {c["id"]: c for c in workspace if c.get("id")}
    by_name: dict[str, dict] = {}
    for c in workspace:
        by_name.setdefault(c.get("name") or "", c)

    run.actions = plan(survivors, by_id, by_name)
    match_stage(run.ledger.stage("match"), run.actions)

    if apply:
        apply_actions(provider, [a for a in run.actions if not a.stop],
                      run.ledger.stage("apply"), sheet_id=sheet_id,
                      write_cell=write_cell, log=log)
        workspace = provider.campaigns_raw()
        by_id = {c["id"]: c for c in workspace if c.get("id")}

    run.checks = check_stage(run.ledger.stage("check"), run.actions, by_id)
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
        else:
            source = f"row{a.source_row} {_short(a.source_id)}"
            reason = a.source_why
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


def selftest() -> bool:
    """Fixtures only, no network, no sheet: one row per closed stop reason,
    run through every judge and every stage."""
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

    print("\nstage: table")
    ledger = Ledger(TOOL, vocabulary=VOCABULARY)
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

    print("\nstage: match")
    workspace = _fixture_workspace()
    by_id = {c["id"]: c for c in workspace}
    by_name = {c["name"]: c for c in workspace}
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
    by_name_with_clone = dict(by_name, **{row8.name: stray})
    by_id_with_clone = dict(by_id, **{"c-stray-clone": stray})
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
    check("a column-B id beats a name match, whatever the tab order: row 2 "
          "does not adopt the campaign row 3 declares",
          [(a.action, a.campaign_id) for a in declared_later],
          [("create", None), ("rename", "c-unchanged")])

    print("\nstage: check (dry — current Instantly state)")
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
          judge_check(row, "c1", _fixture_campaign("c1", row.name, text_only=False), None),
          ("check:not_configured", "text_only"))
    check("not_configured: empty email_list",
          judge_check(row, "c1", _fixture_campaign("c1", row.name, email_list=[]), None),
          ("check:not_configured", "email_list"))
    check("not_configured: bcc missing",
          judge_check(row, "c1", _fixture_campaign("c1", row.name, bcc_list=["x@y.com"]), None),
          ("check:not_configured", "bcc_list"))

    print("\nstage: orphans")
    orphan_stage = ledger.stage("orphans")
    orphans, ignored = orphans_stage(orphan_stage, workspace, set(tab_campaign_ids(rows)))
    check("orphan: slash-named, not in the tab",
          [o["id"] for o in orphans], ["c-adopt", "c-orphan"])
    check("a list campaign without a slash is ignored, not an orphan", ignored, 1)
    check("orphans balance", orphan_stage.to_dict()["arrived"],
          orphan_stage.to_dict()["passed"] + len(orphan_stage._stopped))
    check("the whole ledger balances", ledger.balanced(), True)

    print("\ncreate bodies")
    source = by_id["c-podcast"]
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
                                by_id["c-unchanged"], placeholder=True)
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

    print("\nstage: apply (fake client, fake sheet)")
    fake = FakeInstantly(_fixture_workspace())
    written: list[tuple] = []
    apply_ledger = Ledger(TOOL, vocabulary=VOCABULARY)
    apply_stage = apply_ledger.stage("apply")
    live_actions = [a for a in plan(survivors, {c["id"]: c for c in fake.campaigns_raw()},
                                    {c["name"]: c for c in fake.campaigns_raw()})
                    if not a.stop]
    apply_actions(fake, live_actions, apply_stage, sheet_id="fake",
                  write_cell=lambda s, r, v: written.append((r, v)))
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
    check("ids are written back into the sheet",
          [r for r, _ in written], [4, 5, 6, 8, 9])
    check("every row of the tab now resolves",
          all(a.effective_id for a in live_actions), True)

    fake2 = FakeInstantly(_fixture_workspace(), silent_fields=("name",))
    silent_ledger = Ledger(TOOL, vocabulary=VOCABULARY)
    silent_stage = silent_ledger.stage("apply")
    renames = [a for a in plan(survivors, {c["id"]: c for c in fake2.campaigns_raw()},
                               {c["name"]: c for c in fake2.campaigns_raw()})
               if a.action == "rename"]
    apply_actions(fake2, renames, silent_stage, sheet_id="fake",
                  write_cell=lambda *a: None)
    check("a rename Instantly 2xx'd but never applied is verify_failed",
          {s.reason for s in silent_stage._stopped}, {"apply:verify_failed"})

    fake3 = FakeInstantly(_fixture_workspace(), fail_post="COPY PENDING")
    err_ledger = Ledger(TOOL, vocabulary=VOCABULARY)
    err_stage = err_ledger.stage("apply")
    content_rows = [a for a in plan(survivors, {c["id"]: c for c in fake3.campaigns_raw()},
                                    {c["name"]: c for c in fake3.campaigns_raw()})
                    if a.action == "create" and a.row.parts.approach == "content"]
    apply_actions(fake3, content_rows, err_stage, sheet_id="fake", write_cell=lambda *a: None)
    check("an unrecoverable create error is api_error",
          {s.reason for s in err_stage._stopped}, {"apply:api_error"})

    fake4 = FakeInstantly(_fixture_workspace())
    sheet_ledger = Ledger(TOOL, vocabulary=VOCABULARY)
    sheet_stage = sheet_ledger.stage("apply")
    adopts = [a for a in plan(survivors, {c["id"]: c for c in fake4.campaigns_raw()},
                              {c["name"]: c for c in fake4.campaigns_raw()})
              if a.action == "adopt"]

    def _boom(*_):
        raise RuntimeError("gsheets exited 1: permission denied")

    apply_actions(fake4, adopts, sheet_stage, sheet_id="fake", write_cell=_boom)
    check("a failed sheet write is sheet_write_failed",
          {s.reason for s in sheet_stage._stopped}, {"apply:sheet_write_failed"})

    print("\nthe whole run, applied against the fake (the convergence test)")
    grid = read_fixture(fixture)
    converged = FakeInstantly(_fixture_workspace())
    cells: list[tuple] = []
    run = reconcile(converged, grid, apply=True, sheet_id="fake",
                    write_cell=lambda s, r, v: cells.append((r, v)))
    check("every stage balances", run.ledger.balanced(), True)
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
    args = p.parse_args(argv)

    if args.selftest:
        ok = selftest()
        print("\nSELFTEST " + ("PASSED" if ok else "FAILED"))
        return 0 if ok else 1

    # This tool is Instantly-only by design (10-smartlead-migration.md §1.6):
    # it works on raw Instantly dicts (build_create_body, judge_check,
    # _canonical_sequences), so it constructs InstantlyProvider directly
    # rather than going through provider.get(), which could hand back a
    # different vendor's client.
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

    run = reconcile(provider, grid, apply=args.apply, sheet_id=args.sheet,
                    log=lambda m: print(m, file=sys.stderr))

    _print_run(run.actions, run.checks, run.orphans, run.ignored)
    print("\n" + run.ledger.render())

    extra = {
        "sheet": {"id": args.sheet, "tab": TAB, "rows": len(run.rows),
                  "blank_rows": run.blanks,
                  "bad_rows": len(run.rows) - len(run.actions)},
        # `tab_id` is what column B holds (after an apply, what it now holds);
        # `resolved_id` is the campaign this row already IS — null on a create,
        # even when the tab still carries a shared id it is losing.
        "plan": [{"row": a.row.row, "name": a.row.name, "action": a.action,
                  "tab_id": a.effective_id or None, "resolved_id": a.campaign_id,
                  "current_name": a.current_name,
                  "source_row": a.source_row, "source_id": a.source_id,
                  "source_why": a.source_why, "stop": a.stop, "detail": a.detail,
                  "live": a.row.live, "required_vars": list(a.row.required_vars)}
                 for a in run.actions],
        "check": run.checks,
        "orphans": run.orphans,
        "ignored_campaigns": run.ignored,
    }
    path, report = write_report(tool=TOOL, label=run_label(args.label, args.apply),
                                ledger=run.ledger, started=started, ended=now_iso(),
                                applied=args.apply, extra=extra,
                                directory=runs_dir("ingest"))
    print(f"\nwrote {path}", file=sys.stderr)

    failed = run.failed_checks
    if failed:
        print(f"\nROUTING TEST FAILED: {len(failed)} of {len(run.checks)} tab rows are not "
              f"one correctly named campaign", file=sys.stderr)
    if not report["balanced"]:
        print("\nLEDGER DID NOT BALANCE", file=sys.stderr)
    return 1 if (failed or not report["balanced"]) else 0


if __name__ == "__main__":
    sys.exit(main())
