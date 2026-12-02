"""
tools/ingest/sales_campaigns.py: operator CLI for the 4 production sales
hook x magnet Smartlead campaigns and their dev twins (DS-8; CONTEXT.md
§3.11, §3.14 "Campaigns, activation, repair").

Dry by default. Every subcommand that could write anything to a live
system takes `--apply`; without it, every subcommand prints what it would
do and touches nothing. stdlib + relative imports only at module level
(this ships in the Lambda zip): `tools.planner` (sheet writes for `rows`/
`status`) and W4's `tools/ingest/sales_send.py` (built in parallel, this
module calls `readback_lead` and its per-lead parsing, when present) are
imported lazily, inside the functions that need them, never at the top.
Where `sales_send` isn't available yet, a documented local fallback keeps
every subcommand working; `--selftest` exercises both paths (it injects a
fake `sales_send` module into `sys.modules` for the "W4 has landed" half
of the coverage).

    python3 -m tools.ingest.sales_campaigns rows [--apply]
    python3 -m tools.ingest.sales_campaigns status --to Live|Planning [--archive-legacy] [--apply]
    python3 -m tools.ingest.sales_campaigns inspect [--env prod|dev] [--legacy] [--lead EMAIL] [--apply]
    python3 -m tools.ingest.sales_campaigns campaigns --env dev [--apply] [--sender EMAIL]
    python3 -m tools.ingest.sales_campaigns render-test (--person RID | --fixture F) --to ADDR
        [--campaign magnet|render-check|unpush-check|readback-check] [--allow-draft]
        [--no-activate] [--force-mismatch] [--apply]
    python3 -m tools.ingest.sales_campaigns readback (--email ADDR | --batch LABEL) [--env prod|dev]
    python3 -m tools.ingest.sales_campaigns unpush --batch B [--lead E] [--fix [--resume]]
        [--active-ok] [--apply]
    python3 -m tools.ingest.sales_campaigns unpush --email E --env dev [--fix] [--apply]
    python3 -m tools.ingest.sales_campaigns activate --env prod --batch B [--batch B2] [--apply]
    python3 -m tools.ingest.sales_campaigns set-magnet --person RID --magnet ID [--hook ID] [--apply]
    python3 -m tools.ingest.sales_campaigns canary --stage s2 --magnet ID --level L [--apply]
    python3 -m tools.ingest.sales_campaigns canary-clean [--apply]
    python3 -m tools.ingest.sales_campaigns exercise-plan --stage s1|s3 [--apply]
    python3 -m tools.ingest.sales_campaigns --selftest
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import urllib.parse
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from . import account_state
from . import canary
from . import copy_doc
from .smartlead import SmartleadError, SmartleadProvider, html_field

# ---------------------------------------------------------------- constants

SHEET_ID = "1kQGmoW1n1RA4n_nzf9867MzVTI272-hhx_TMU48no90"  # the planner's own sheet (campaign_reconcile.SHEET_ID)
CAMPAIGNS_TAB = "Campaigns"

PROD_CAMPAIGN_NAMES: tuple[str, ...] = (
    "sales/Leasing/L4/C-suite/11-250/magnet",
    "sales/Leasing/L3/Head/11-250/magnet",
    "sales/Leasing/L2/Manager/11-250/magnet",
    "sales/Leasing/L1/Agent/11-250/magnet",
)
DEV_MAGNET_CAMPAIGN = "dev-e2e/sales/magnet"
DEV_RENDER_CHECK_CAMPAIGN = "dev-e2e/sales/render-check"
DEV_UNPUSH_CHECK_CAMPAIGN = "dev-e2e/sales/unpush-check"
DEV_READBACK_CHECK_CAMPAIGN = "dev-e2e/sales/readback-check"
DEV_CAMPAIGN_NAMES: tuple[str, ...] = (
    DEV_MAGNET_CAMPAIGN, DEV_RENDER_CHECK_CAMPAIGN, DEV_UNPUSH_CHECK_CAMPAIGN,
    DEV_READBACK_CHECK_CAMPAIGN)

# The 4 legacy email sales campaigns `rows` copies persona/Department/
# Share %/Employee_range/sub-niche from, one donor per level (CONTEXT.md
# §3.14 "rows"; L1 has no slow-listing row, only intro).
SHARE_DONOR_BY_LEVEL: dict[str, str] = {
    "L4": "sales/Leasing/L4/C-suite/11-250/slow-listing",
    "L3": "sales/Leasing/L3/Head/11-250/slow-listing",
    "L2": "sales/Leasing/L2/Manager/11-250/slow-listing",
    "L1": "sales/Leasing/L1/Agent/11-250/intro",
}
# The 5 legacy email sales rows `status --archive-legacy` sets Archived and
# `inspect --legacy` lists (CONTEXT.md §3.14 "status"/"inspect", the PRD's
# "the 5 legacy email sales rows go to Archived"). One more than
# SHARE_DONOR_BY_LEVEL above: L4 has TWO legacy rows (slow-listing is the
# Share % donor; listing-named has no donor role at all, but it is still a
# live email sales row that must retire with its siblings).
LEGACY_ARCHIVE_NAMES: tuple[str, ...] = (
    "sales/Leasing/L4/C-suite/11-250/slow-listing",
    "sales/Leasing/L4/C-suite/11-250/listing-named",
    "sales/Leasing/L3/Head/11-250/slow-listing",
    "sales/Leasing/L2/Manager/11-250/slow-listing",
    "sales/Leasing/L1/Agent/11-250/intro",
)
FALLBACK_BY_LEVEL: dict[str, str] = {
    "L4": "content/Leasing/L4/C-suite/11-250/advice",
    "L3": "podcast/Leasing/L3/Head/11-250/guest-invite",
    "L2": "content/Leasing/L2/Manager/11-250/advice",
    "L1": "content/Leasing/L1/Agent/11-250/advice",
}
# Column order L4 -> L1, matching PROD_CAMPAIGN_NAMES.
LEVELS_IN_ORDER: tuple[str, ...] = ("L4", "L3", "L2", "L1")

REQUIRED_VARS: tuple[str, ...] = copy_doc.PER_LEAD_TOKENS  # ("subject_1","email_1","email_2","email_3")

# The header row this module reads/writes on the Campaigns tab, by logical
# name (mirrors `tools/planner/sheet.py`'s CAMPAIGN_HEADERS literally, kept
# as its own copy here rather than importing tools.planner at module level,
# see the module docstring).
HEADER_TEXT: dict[str, str] = {
    "name": "name", "status": "Status", "approach": "Approach", "use_case": "copy-angle",
    "department": "Department", "niche": "niche", "sub_niche": "sub-niche",
    "target_level": "target_level", "persona": "persona", "employee_range": "Employee_range",
    "required_vars": "required vars", "channel": "channel", "share": "Share %",
    "fallback": "Fallback", "smartlead_id": "Smartlead id",
}
# What `rows` copies from the level's donor row, verbatim.
COPIED_FIELDS: tuple[str, ...] = ("persona", "department", "share", "employee_range", "sub_niche")

# The diff-vs baseline `inspect` reports against (CONTEXT.md §3.14's exact
# phrase "diff vs 4086413", the legacy L4 C-suite slow-listing campaign,
# whose pool is the live production fleet).
BASELINE_SENDER_CAMPAIGN_ID = "4086413"


# -------------------------------------------------------------- header/grid

def _norm_header(text) -> str:
    """Lowercase/trimmed, spaces-underscores-hyphens equivalent, the same
    rule `tools/planner/sheet.py:_norm_header` uses, copied rather than
    imported (module-level tools.planner import is never allowed here)."""
    import re
    return re.sub(r"[\s_\-]+", " ", str(text or "").strip().lower()).strip()


def header_index(header_row: list) -> dict[str, int]:
    """`{logical_name: 0-based column index}` for every name in HEADER_TEXT
    that is present on `header_row`. Silently omits one that's missing
    (callers that need it raise their own clear error); a name that
    appears twice raises, ambiguous, never guessed."""
    wanted = {_norm_header(v): k for k, v in HEADER_TEXT.items()}
    seen: dict[str, list[int]] = {}
    for i, cell in enumerate(header_row or []):
        norm = _norm_header(cell)
        if norm in wanted:
            seen.setdefault(wanted[norm], []).append(i)
    dupes = {k: idx for k, idx in seen.items() if len(idx) > 1}
    if dupes:
        raise ValueError(f"Campaigns tab: repeated header(s) for {sorted(dupes)}")
    return {k: idx[0] for k, idx in seen.items()}


def col_letter(index: int) -> str:
    """1-based column index -> spreadsheet column letters (same rule as
    `tools/planner/sheet.py:col_letter`, copied for the same Lambda-safety
    reason the rest of this module's header handling is)."""
    letters = ""
    n = index
    while n > 0:
        n, remainder = divmod(n - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _cell(row: list, idx: dict, key: str) -> str:
    i = idx.get(key)
    if i is None or i >= len(row):
        return ""
    return str(row[i] or "")


# --------------------------------------------------------------------- rows

def build_new_rows(grid: list[list]) -> tuple[list[dict[str, str]], list[str]]:
    """PURE (CONTEXT.md §3.14 "rows"): given the Campaigns tab's current
    `grid` (row 0 = header), returns `(new_rows, refused)`.

    `new_rows` is the 4 magnet rows to append, L4 to L1, each a
    `{header_key: value}` dict built by copying `persona`/`Department`/
    `Share %`/`Employee_range`/`sub-niche` from that level's donor legacy
    row, with `target_level` from the name's level token, `niche` fixed to
    "Property Management", `Status` "Planning", `Approach` "sales",
    `copy-angle`/`Offer` "magnet", `required vars` the 4 per-lead tokens,
    `channel` "Email", and `Fallback` the level's content/podcast row.

    `refused` lists any of the 4 target names that already exist on the
    tab, when non-empty, the caller must append NOTHING (a partial
    append would silently duplicate work on the next run)."""
    if not grid:
        return [], list(PROD_CAMPAIGN_NAMES)
    idx = header_index(grid[0])
    for required in ("name", "status", "approach", "use_case", "department", "niche",
                     "sub_niche", "target_level", "persona", "employee_range",
                     "required_vars", "channel"):
        if required not in idx:
            raise ValueError(f"Campaigns tab: missing required header {HEADER_TEXT[required]!r}")
    by_name: dict[str, list] = {}
    for row in grid[1:]:
        name = _cell(row, idx, "name").strip()
        if name:
            by_name[name] = row

    refused = [name for name in PROD_CAMPAIGN_NAMES if name in by_name]
    if refused:
        return [], refused

    new_rows: list[dict[str, str]] = []
    for level, name in zip(LEVELS_IN_ORDER, PROD_CAMPAIGN_NAMES):
        donor_name = SHARE_DONOR_BY_LEVEL[level]
        donor = by_name.get(donor_name)
        if donor is None:
            raise ValueError(f"Campaigns tab: donor row {donor_name!r} for level {level} not found")
        new_row = {k: _cell(donor, idx, k) for k in COPIED_FIELDS}
        new_row.update({
            "name": name,
            "status": "Planning",
            "approach": "sales",
            "use_case": "magnet",
            "target_level": level,
            "niche": "Property Management",
            "required_vars": ", ".join(REQUIRED_VARS),
            "channel": "Email",
            "fallback": FALLBACK_BY_LEVEL[level],
        })
        new_rows.append(new_row)
    return new_rows, []


def render_row_values(row: dict[str, str], header_row: list) -> list[str]:
    """`row` (a `{logical_name: value}` dict from `build_new_rows`) as a
    plain value list in `header_row`'s column order. Blank for any
    column this module has no opinion on (Smartlead id included: left for
    `campaign_reconcile --only` to fill on create)."""
    idx = header_index(header_row)
    width = max(idx.values(), default=-1) + 1
    out = [""] * width
    for key, value in row.items():
        i = idx.get(key)
        if i is not None:
            out[i] = value
    return out


def cmd_rows(args) -> int:
    client = _sheet_client(args)
    grid = client.get(f"'{CAMPAIGNS_TAB}'!A1:Z300")
    try:
        new_rows, refused = build_new_rows(grid)
    except ValueError as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    if refused:
        print(f"REFUSED: already on the tab: {', '.join(refused)}; nothing appended",
              file=sys.stderr)
        return 2
    header = grid[0] if grid else []
    values = [render_row_values(r, header) for r in new_rows]
    next_row = len(grid) + 1
    a1 = f"'{CAMPAIGNS_TAB}'!A{next_row}:Z{next_row + len(values) - 1}"
    print(f"{'would append' if not args.apply else 'appending'} {len(values)} row(s) at {a1}:")
    for r in new_rows:
        print(f"  {r['name']} · level {r['target_level']} · persona {r.get('persona', '')} "
              f"· share {r.get('share', '')} · fallback {r['fallback']}")
    if not args.apply:
        print(f"DRY RUN: would write {a1} and read it back")
        return 0
    client.update(a1, values)
    readback = client.get(a1)
    if readback != values:
        print("REFUSED: read-back after append did not match what was sent", file=sys.stderr)
        return 2
    print(f"rows: appended and read back {len(values)} row(s) at {a1}")
    return 0


# -------------------------------------------------------------------- status

def status_updates(grid: list[list], *, to: str, archive_legacy: bool) -> list[tuple[int, int, str]]:
    """PURE: `[(1-based row number, 0-based column index, new value), ...]`
    the 4 magnet rows' Status -> `to`, plus (with `archive_legacy`) the
    5 legacy sales rows' Status -> "Archived". One write per row changed;
    a row already at the target value is left out (no-op writes never
    happen)."""
    if not grid:
        return []
    idx = header_index(grid[0])
    if "name" not in idx or "status" not in idx:
        raise ValueError("Campaigns tab: missing 'name' or 'Status' header")
    legacy_names = set(LEGACY_ARCHIVE_NAMES)
    updates: list[tuple[int, int, str]] = []
    for row_num, row in enumerate(grid[1:], start=2):
        name = _cell(row, idx, "name").strip()
        if name in PROD_CAMPAIGN_NAMES:
            if _cell(row, idx, "status").strip() != to:
                updates.append((row_num, idx["status"], to))
        elif archive_legacy and name in legacy_names:
            if _cell(row, idx, "status").strip() != "Archived":
                updates.append((row_num, idx["status"], "Archived"))
    return updates


def cmd_status(args) -> int:
    client = _sheet_client(args)
    grid = client.get(f"'{CAMPAIGNS_TAB}'!A1:Z300")
    try:
        updates = status_updates(grid, to=args.to, archive_legacy=args.archive_legacy)
    except ValueError as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    if not updates:
        print("status: nothing to change (every row already at its target status)")
        return 0
    print(f"{'would flip' if not args.apply else 'flipping'} {len(updates)} row(s):")
    for row_num, col, value in updates:
        print(f"  row {row_num} {col_letter(col + 1)} -> {value!r}")
    if not args.apply:
        print("DRY RUN: would write each cell and read it back")
        return 0
    for row_num, col, value in updates:
        a1 = f"'{CAMPAIGNS_TAB}'!{col_letter(col + 1)}{row_num}"
        client.update(a1, [[value]])
        back = client.get(a1)
        if not back or not back[0] or back[0][0] != value:
            print(f"REFUSED: read-back of {a1} did not match {value!r}", file=sys.stderr)
            return 2
    print(f"status: flipped and read back {len(updates)} cell(s)")
    return 0


# ------------------------------------------------------------------- inspect

@dataclass(frozen=True)
class InspectView:
    name: str
    status: str
    delays: tuple[int, ...]
    subjects: tuple[str, ...]
    bodies: tuple[str, ...]
    senders: tuple[str, ...]
    bcc: tuple[str, ...]
    plain_text: bool
    tracking_off: bool
    window: tuple[str, str, str]  # (start, end, timezone)


def view_from_campaign(c) -> InspectView:
    """`c` is a `tools.ingest.provider.Campaign` (real or fake)."""
    sched = c.schedule
    return InspectView(
        name=c.name or "", status=c.status,
        delays=tuple(s.delay_after_days for s in c.steps),
        subjects=tuple((s.variants[0].subject if s.variants else "") for s in c.steps),
        bodies=tuple((s.variants[0].body if s.variants else "") for s in c.steps),
        senders=tuple(c.senders), bcc=tuple(c.bcc), plain_text=bool(c.text_only),
        tracking_off=not (c.link_tracking or c.open_tracking),
        window=((sched.start or "") if sched else "", (sched.end or "") if sched else "",
               (sched.timezone or "") if sched else ""),
    )


def format_inspect_line(view: InspectView, *, baseline_senders: tuple[str, ...] | None = None) -> str:
    """CONTEXT.md §3.14's exact phrasing: `… · status DRAFTED · delays
    [3, 5, 0] · subjects [...] · bodies [...] · senders 138 (diff vs
    4086413: 0) · bcc luka+crm@riverwelldata.com · plain_text True · tracking off ·
    window <days> <hours> <tz> …`."""
    diff = "n/a" if baseline_senders is None else len(set(view.senders) ^ set(baseline_senders))
    subjects = json.dumps(list(view.subjects))
    bodies = json.dumps([b[:40] + ("…" if len(b) > 40 else "") for b in view.bodies])
    return (f"{view.name} · status {view.status.upper()} · delays {list(view.delays)} "
            f"· subjects {subjects} · bodies {bodies} "
            f"· senders {len(view.senders)} (diff vs {BASELINE_SENDER_CAMPAIGN_ID}: {diff}) "
            f"· bcc {', '.join(view.bcc) or '(none)'} · plain_text {view.plain_text} "
            f"· tracking {'off' if view.tracking_off else 'on'} "
            f"· window {view.window[0]}-{view.window[1]} {view.window[2]}")


# Smartlead's own per-lead status word -> our plain vocabulary, for
# `inspect --lead` only (CONTEXT.md §3.14: "prints the lead's ACTIVE or
# PAUSED"). Anything not named here (COMPLETED, BLOCKED) prints as-is.
_LEAD_STATUS_WORD: dict[str, str] = {"INPROGRESS": "ACTIVE"}


def cmd_inspect(args) -> int:
    provider = _provider(args.env, apply=False)
    names = list(PROD_CAMPAIGN_NAMES if args.env != "dev" else DEV_CAMPAIGN_NAMES)
    if args.legacy:
        names += list(LEGACY_ARCHIVE_NAMES)
    ids_by_name = _campaign_ids(args.env)
    baseline = None
    baseline_id = ids_by_name.get(SHARE_DONOR_BY_LEVEL["L4"]) or BASELINE_SENDER_CAMPAIGN_ID
    baseline_campaign = provider.campaign(baseline_id)
    if baseline_campaign is not None:
        baseline = tuple(baseline_campaign.senders)
    for name in names:
        cid = ids_by_name.get(name)
        if cid is None:
            print(f"{name} · no id on the tab yet")
            continue
        c = provider.campaign(cid)
        if c is None:
            print(f"{name} · id {cid} not found")
            continue
        print(format_inspect_line(view_from_campaign(c), baseline_senders=baseline))
        if args.legacy and name in LEGACY_ARCHIVE_NAMES:
            counts = provider.lead_status_counts(cid)
            print(f"  lead status counts {counts}")
    if args.lead:
        attio = _attio_client(apply=False)
        _inspect_lead(provider, attio, args.lead, ids_by_name, env=args.env)
    return 0


def _inspect_lead(provider, attio, email: str, ids_by_name: dict[str, str],
                  *, env: str = "prod") -> None:
    """CONTEXT.md §3.14 "inspect --lead": the lead's OWN campaign, found by
    actual Smartlead membership (`campaigns_holding`), never "whichever
    named campaign happens to come first", since `provider._resolve_lead_id`
    alone only proves the lead EXISTS somewhere, not which of the named
    campaigns it is in; the lead's own ACTIVE/PAUSED status, never the
    campaign's; and the 4 field-equal lines the same comparison `readback`
    uses (expected from Attio's `review_email` + `send_vars`, actual from
    the lead's own `custom_fields`)."""
    held = provider.campaigns_holding([email]).get(email.strip().lower(), set())
    name_by_id = {cid: name for name, cid in ids_by_name.items()}
    matches = [cid for cid in held if cid in name_by_id]
    if not matches:
        print(f"{email} · not found in any named campaign")
        return
    cid = matches[0]
    name = name_by_id[cid]
    from .smartlead import _lead_row_from_response, _lead_status_for_campaign
    resp = provider._request("GET", "/leads/", params={"email": email})
    row = _lead_row_from_response(resp) or {}
    raw_status = _lead_status_for_campaign(row, cid) or "UNKNOWN"
    print(f"{email} · {name} · {_LEAD_STATUS_WORD.get(raw_status, raw_status)}")
    send_vars, review_email_text = {}, ""
    if env == "dev" and canary.is_e2e(email):
        # Same overlay fallback `_unpush_one_dev`/`_readback_one_email`
        # use (verifier finding 2b): an e2e seed has no Attio person,
        # so the Attio query below would always read 'not found' and
        # falsely report every field as 'differs'. `send_vars` and
        # `review_email` come from the dev overlay doc `render-test
        # --apply` wrote.
        entry = read_dev_overlay_entry(email)
        if entry is not None:
            send_vars = entry.get("send_vars") or {}
            review_email_text = entry.get("review_email", "")
    else:
        from .attio import Attio
        people = attio.query("people", filter={"email_addresses": email})
        person = people[0] if people else None
        if person is not None:
            send_vars_raw = Attio.value(person, "send_vars") or "{}"
            send_vars = json.loads(send_vars_raw) if isinstance(send_vars_raw, str) else (send_vars_raw or {})
            review_email_text = Attio.value(person, "review_email") or ""
    try:
        expected = per_lead_vars(review_email_text, send_vars)
    except ValueError:
        expected = {k: "" for k in REQUIRED_VARS}
    eq = fields_equal(expected, row.get("custom_fields") or {})
    for key in REQUIRED_VARS:
        label = "subject" if key == "subject_1" else key
        print(f"  {label} {'equal' if eq.get(key, False) else 'differs'}")


# ---------------------------------------------------------------- campaigns

def dev_campaign_configs(sender: str) -> dict[str, dict]:
    """PURE: the 4 dev campaigns' create configs (CONTEXT.md §3.11 "Dev").
    24/7 Etc/GMT, gap 3, 50/day. `magnet`, `unpush-check` and
    `readback-check` share the real 3-step shape, delays [0, 0, 0] in our
    after-semantics (PROBE-0: a newly STARTed campaign sends step 1 within
    about 30 seconds; steps 2 and 3 thread under it and send on Smartlead's
    own ~36-minute scheduler tick, so the [1, 1, 0] fallback is never
    needed). `render-check` is the one-step twin render-test targets to
    prove rendering alone, all 4 per-lead values combined into a single
    body rather than spread across 3 real steps."""
    schedule = {"timezone": "Etc/GMT", "days_of_the_week": [0, 1, 2, 3, 4, 5, 6],
                "start_hour": "00:00", "end_hour": "23:59",
                "min_time_btw_emails": 3, "max_new_leads_per_day": 50}
    settings = {"send_as_plain_text": True, "track_settings": ["DONT_EMAIL_OPEN", "DONT_LINK_CLICK"]}
    from .provider import Step, Variant
    magnet_steps = [Step(delay_after_days=0, variants=(Variant("{{subject_1}}", "{{email_1}}"),)),
                   Step(delay_after_days=0, variants=(Variant("", "{{email_2}}"),)),
                   Step(delay_after_days=0, variants=(Variant("", "{{email_3}}"),))]
    # Frozen byte for byte (CONTEXT.md §3.11): the "{{email_1}}..." body
    # text itself, not just the 3 tokens somewhere inside it.
    render_check_steps = [Step(delay_after_days=0, variants=(Variant(
        "{{subject_1}}",
        "{{email_1}}\n\n--- email 2 ---\n\n{{email_2}}\n\n--- email 3 ---\n\n{{email_3}}"),))]
    return {
        DEV_MAGNET_CAMPAIGN: {"steps": magnet_steps, "settings": settings, "schedule": schedule,
                             "senders": [sender]},
        DEV_RENDER_CHECK_CAMPAIGN: {"steps": render_check_steps, "settings": settings,
                                    "schedule": schedule, "senders": [sender]},
        DEV_UNPUSH_CHECK_CAMPAIGN: {"steps": magnet_steps, "settings": settings, "schedule": schedule,
                                    "senders": [sender]},
        DEV_READBACK_CHECK_CAMPAIGN: {"steps": magnet_steps, "settings": settings, "schedule": schedule,
                                      "senders": [sender]},
    }


def cmd_campaigns(args) -> int:
    if args.env != "dev":
        print("REFUSED: campaigns --env prod is not a thing, prod rows go through "
              "'sales_campaigns rows' then 'campaign_reconcile --only NAME --apply'",
              file=sys.stderr)
        return 2
    from .referrals import DEV_SENDER
    sender = args.sender or DEV_SENDER
    provider = _provider("dev", apply=args.apply)
    configs = dev_campaign_configs(sender)
    created = {}
    for name, config in configs.items():
        print(f"{'would create' if not args.apply else 'creating'} {name} (sender {sender})")
        if args.apply:
            campaign = provider.create_campaign(name, config)
            created[name] = campaign.id
    if args.apply:
        print(f"SALES_DEV_CAMPAIGNS_JSON={json.dumps(created)}")
    else:
        print(f"DRY RUN: would create the {len(DEV_CAMPAIGN_NAMES)} dev campaigns "
              f"and print SALES_DEV_CAMPAIGNS_JSON")
    return 0


# -------------------------------------------------------------- render-test

def per_lead_vars(review_email_text: str, send_vars: dict) -> dict:
    """The 4 custom_variables for a per-lead push: `subject_1`/`email_1`
    from the parsed, APPROVED `review_email` text (never re-derived from
    send_vars, which may be stale once Luka edits the draft. CONTEXT.md
    §3.9/§3.14), `email_2`/`email_3` from `send_vars` (code-filled, never
    hand-edited). Prefers W4's `sales_send.per_lead_vars` when that module
    is importable; this is the documented local fallback otherwise, and
    the one `--selftest` exercises when it hasn't injected a fake."""
    try:
        from . import sales_send  # type: ignore
        return sales_send.per_lead_vars(review_email_text, send_vars)
    except ImportError:
        pass
    parsed = parse_review_email_fallback(review_email_text)
    if parsed is None:
        raise ValueError("per_lead_vars: review_email does not parse (no Subject line found)")
    subject, body = parsed
    return {"subject_1": subject, "email_1": body,
            "email_2": send_vars.get("email_2", ""), "email_3": send_vars.get("email_3", "")}


def parse_review_email_fallback(text: str):
    """A minimal stand-in for `sales_send.parse_review_email` (CONTEXT.md
    §3.9), used only until that module exists. Skips leading
    `campaign|pair|verifier|variant [a-z]:` header lines and blanks, then
    requires a `Subject:` line; the rest (leading blanks dropped,
    stripped) is the body. `None` when there is no Subject line or the
    body is empty."""
    import re
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines = [ln.rstrip() for ln in lines]
    i = 0
    header_re = re.compile(r"^(campaign|pair|verifier|variant [a-z])\s*:", re.IGNORECASE)
    while i < len(lines) and (not lines[i].strip() or header_re.match(lines[i])):
        i += 1
    if i >= len(lines) or not re.match(r"^subject:\s*(.*)$", lines[i], re.IGNORECASE):
        return None
    subject = re.match(r"^subject:\s*(.*)$", lines[i], re.IGNORECASE).group(1)
    if not subject.strip():
        return None
    rest = lines[i + 1:]
    while rest and not rest[0].strip():
        rest = rest[1:]
    while rest and not rest[-1].strip():
        rest = rest[:-1]
    body = "\n".join(rest).strip()
    if not body:
        return None
    return subject, body


def build_render_test_payload(*, to_addr: str, first_name: str, last_name: str,
                              company_name: str, review_email_text: str, send_vars: dict) -> dict:
    """PURE: the `add_lead` payload `render-test` pushes. Only email and
    names swapped for the seed address (CONTEXT.md §3.14 "render-test").
    `custom_fields` is intentionally left for `smartlead.lead_body` to
    build (never built here), so the HTML conversion happens in the one
    place it's specified to."""
    cv = per_lead_vars(review_email_text, send_vars)
    return {"email": to_addr, "first_name": first_name, "last_name": last_name,
            "company_name": company_name, "custom_variables": cv}


def per_lead_hold(person: dict, send_vars: dict, campaign_name: str):
    """render-test's own one-person hold check (CONTEXT.md §3.14 "Dispatch
    per-lead path" steps 1/2/4/5/6/7, in that order). It never calls W4's
    real `sales_send.per_lead_hold` directly: that function's staleness
    check (step 3: `_batch`/`rendered_ids`) and magnet-repeat check (step
    8: `sent_magnets`) both need batch history (a review report, who else
    this batch already rendered, who this person already received) that
    a one-off render-test invocation, outside any batch, never has.
    `batch` and `rendered_ids` are required keyword args on the real
    function, with no sentinel that means "skip me": passing `batch=""`
    (an earlier version tried `dispatch.per_lead_hold`, which never
    existed, so this always silently fell through to the equivalent of
    what follows) would hit its unconditional `not batch` branch and
    refuse every person, approved or not. So this stays a standalone
    check: the same hook_status/blank-id checks the real function runs
    with no batch dependency, plus (steps 6/7, lazy import, never
    required) the review_email-parses and email_2/email_3 structural
    checks when `sales_send` happens to be importable. `None` means clear
    to push."""
    sv = send_vars or {}
    if not sv:
        return "push:review_pending", f"no send_vars written for {campaign_name}"
    from . import dispatch
    from .attio import Attio
    status = Attio.value(person, dispatch.HOOK_STATUS)
    if status == dispatch.REJECTED:
        return "push:review_rejected", "hook_status is 'rejected'"
    if status != dispatch.APPROVED:
        return "push:review_pending", f"hook_status is {status!r}"
    for key in ("_hook_id", "_magnet_id", "_config_version"):
        if not sv.get(key):
            return "push:per_lead_invalid", f"blank {key}"
    try:
        from . import sales_send  # type: ignore
        if sales_send.parse_review_email(Attio.value(person, "review_email")) is None:
            return "push:per_lead_invalid", ("review_email has no Subject line, an empty "
                                             "subject or an empty body")
        for k in ("email_2", "email_3"):
            problems = sales_send.followup_problems(sv.get(k))
            if problems:
                return "push:per_lead_invalid", f"{k}: {', '.join(problems)}"
    except (ImportError, AttributeError):
        pass
    return None


_RENDER_TEST_CAMPAIGNS: dict[str, str] = {
    "magnet": DEV_MAGNET_CAMPAIGN, "render-check": DEV_RENDER_CHECK_CAMPAIGN,
    "unpush-check": DEV_UNPUSH_CHECK_CAMPAIGN, "readback-check": DEV_READBACK_CHECK_CAMPAIGN,
}


def _render_test_should_activate(campaign_name: str, no_activate: bool) -> bool:
    """`unpush-check` never activates, whatever the flag (CONTEXT.md §3.11:
    it stays DRAFTED so `unpush` has a never-started lead to work on).
    `--no-activate` holds off the rest."""
    if no_activate or campaign_name == DEV_UNPUSH_CHECK_CAMPAIGN:
        return False
    return True


def _activate_one(provider, cid: str, *, apply: bool) -> None:
    c = provider.campaign(cid)
    if c is not None and c.status == "active":
        print("already active")
        return
    print(f"{'would activate' if not apply else 'activating'} ({cid})")
    if apply:
        provider.activate(cid)


def cmd_render_test(args) -> int:
    attio = _attio_client(apply=False)
    person, company, review_email_text, send_vars = _render_test_source(args, attio)
    hold_campaign = send_vars.get("_campaign", "") if isinstance(send_vars, dict) else ""
    hold = per_lead_hold(person, send_vars, hold_campaign)
    if hold is not None:
        code, reason = hold
        if not (code == "push:review_pending" and args.allow_draft):
            print(f"REFUSED: per_lead_hold {code}: {reason}", file=sys.stderr)
            return 2
    try:
        payload = build_render_test_payload(
            to_addr=args.to, first_name="E2E", last_name="Render",
            company_name=company, review_email_text=review_email_text, send_vars=send_vars)
    except ValueError as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    expected = dict(payload["custom_variables"])
    campaign_name = _RENDER_TEST_CAMPAIGNS[args.campaign]
    print(f"{'would push' if not args.apply else 'pushing'} to {campaign_name}: "
          f"{json.dumps({k: v for k, v in payload.items() if k != 'custom_variables'})}")
    for k in REQUIRED_VARS:
        print(f"  {k}: {payload['custom_variables'].get(k, '')!r}")
    if not args.apply:
        print("DRY RUN: would check the e2e address right before add_lead, push, read back, "
              "and (unless --no-activate, or the campaign is unpush-check) activate")
        return 0
    # The e2e-address and Attio-person refusals run on the FINAL payload's
    # own email, right before add_lead (CONTEXT.md §3.14 "render-test"),
    # never on `args.to` up front: whatever is actually about to be sent is
    # what gets checked.
    final_addr = payload["email"]
    if not canary.is_e2e(final_addr):
        print(f"REFUSED: {final_addr} is not an e2e address (needs the +e2e-<slug> shape)",
              file=sys.stderr)
        return 2
    existing = attio.query("people", filter={"email_addresses": final_addr})
    if existing:
        rid = (existing[0].get("id") or {}).get("record_id", "")
        print(f"REFUSED: {final_addr} is an Attio person ({rid}): use a +e2e-d1-… seed",
              file=sys.stderr)
        return 2
    provider = _provider("dev", apply=True)
    ids = _campaign_ids("dev")
    cid = ids.get(campaign_name)
    if cid is None:
        print(f"REFUSED: no id on record for {campaign_name}", file=sys.stderr)
        return 2
    ok = provider.add_lead(cid, payload)
    if not ok:
        print("REFUSED: add_lead did not confirm", file=sys.stderr)
        return 2
    print(f"render-test: pushed {final_addr} to {campaign_name} ({cid})")
    if args.force_mismatch:
        # CONTEXT.md §3.14: alters email_2 BETWEEN push and read-back,
        # never before push, so the read-back comparison below is proven
        # to actually catch a mismatch rather than quietly agreeing with
        # whatever landed. Dev-only; Smartlead has no in-place field edit,
        # so this is the same delete + re-add shape `unpush --fix` uses.
        mismatched = dict(payload["custom_variables"])
        mismatched["email_2"] = mismatched.get("email_2", "") + " (forced mismatch)"
        provider.delete_lead(cid, final_addr)
        provider.add_lead(cid, {**payload, "custom_variables": mismatched})
    # The SAME per-lead read-back dispatch's own `_enroll_and_push` runs
    # right after every real `add_lead` (CONTEXT.md §3.14 "Per-push
    # read-back and pause"): `sales_send.readback_lead`, lazy import
    # (W4's module, not always on this worktree's path), so
    # `--force-mismatch` proves the live pause path rather than a
    # render-test-only stand-in of it. Where `sales_send` isn't
    # importable yet (this worktree, standalone), falls back to the
    # local `fields_equal` comparison this command always ran before.
    try:
        from . import sales_send  # type: ignore
        rb = sales_send.readback_lead(provider, final_addr, expected)
        rb_ok, rb_field = rb["ok"], rb["field"]
        rb_fields_equal, rb_keys, rb_underscore = rb["fields"], rb["keys"], tuple(rb["underscore_keys"])
    except (ImportError, AttributeError):
        actual = _lead_custom_fields(provider, final_addr) or {}
        rb_keys, rb_underscore = _row_keys(actual)
        rb_fields_equal = fields_equal(expected, actual)
        rb_ok = (rb_keys == len(REQUIRED_VARS) and not rb_underscore
                and all(rb_fields_equal.values()))
        rb_field = next((k for k, v in rb_fields_equal.items() if not v), None)
    # `paused_field` stays None here: a read-back MISMATCH prints the
    # ordinary "<field> differs" line (format_readback_line already names
    # it from `fields_equal`/`key_count`/`underscore_keys`); `paused_field`
    # is reserved for a row this module could not even find a lead for
    # (the `_readback_batch` "not_found" case). The pause ITSELF (the
    # per-push action below) is reported on its own lines.
    row = ReadbackRow(email=final_addr, campaign=campaign_name, paused_field=None,
                      fields_equal=rb_fields_equal, luka_edit=False,
                      key_count=rb_keys, underscore_keys=rb_underscore)
    print(format_readback_line(row))
    from .attio import Attio
    title = Attio.value(person, "job_title") or "" if person else ""
    level = Attio.value(person, "target_level") or "" if person else ""
    enrollment_outcome = "Active"
    if not rb_ok:
        # Mismatch: the real per-push pause path (CONTEXT.md §3.14),
        # fenced to the 4 magnet names and `dev-e2e/` names, which is
        # exactly where render-test always pushes. A failed pause call
        # prints a line starting `!!!` and never activates or claims the
        # lead is a clean push.
        paused_ok = provider.pause_lead(cid, final_addr)
        print(f"PER-LEAD paused {1 if paused_ok else 0}")
        print(f"{final_addr}: status {'PAUSED' if paused_ok else 'PAUSE FAILED'}")
        if not paused_ok:
            print(f"!!! {final_addr}: pause_lead did not confirm after a read-back mismatch",
                  file=sys.stderr)
            return 2
        enrollment_outcome = "Paused"
    overlay_entry = {
        "email": final_addr, "first_name": payload["first_name"], "last_name": payload["last_name"],
        "title": title, "level": level, "company": company, "send_vars": send_vars,
        # Additive, beyond CONTEXT.md §3.14's named keys: the approved
        # review_email text itself, never stored anywhere else for an
        # e2e seed (it has no Attio person). `unpush --email --env dev
        # --fix` (F15.9) needs it to recompute the 4 fields the same way
        # the Attio-backed `--lead` path does from a real person's
        # `review_email` attribute; without it there is no source of
        # truth to repair from.
        "review_email": review_email_text,
        "enrollment": {"campaign_name": campaign_name, "smartlead_campaign_id": cid,
                      "lane": "sales", "outcome": enrollment_outcome,
                      "hook_id": send_vars.get("_hook_id"), "magnet_id": send_vars.get("_magnet_id"),
                      "config_version": send_vars.get("_config_version")},
    }
    write_dev_overlay_entry(overlay_entry)
    print(f"render-test: wrote the dev overlay entry for {final_addr}")
    if enrollment_outcome == "Paused":
        print(f"{campaign_name}: left read-back-paused")
    elif _render_test_should_activate(campaign_name, args.no_activate):
        _activate_one(provider, cid, apply=True)
    else:
        print(f"{campaign_name}: left as is (--no-activate or unpush-check)")
    return 0


def _render_test_source(args, attio):
    """Resolves (person, company_name, review_email_text, send_vars) from
    either `--person RID` (live Attio) or `--fixture F` (a local JSON file
    shaped `{person, company_name, review_email, send_vars}`, selftest's
    own path)."""
    if args.fixture:
        with open(args.fixture, encoding="utf-8") as f:
            doc = json.load(f)
        return (doc.get("person"), doc.get("company_name", ""),
               doc.get("review_email", ""), doc.get("send_vars", {}))
    people = attio.by_ids("people", [args.person])
    person = people.get(args.person)
    if person is None:
        raise ValueError(f"no such person {args.person}")
    from .attio import Attio
    review_email_text = Attio.value(person, "review_email") or ""
    send_vars_raw = Attio.value(person, "send_vars") or "{}"
    send_vars = json.loads(send_vars_raw) if isinstance(send_vars_raw, str) else (send_vars_raw or {})
    company_name = _person_company_name(attio, person)
    return person, company_name, review_email_text, send_vars


def _person_company_name(attio, person: dict) -> str:
    """The name of this person's first linked company, the same lookup
    `_render_test_source` already did inline (now shared with `_unpush_one`'s
    `--fix` re-add, which needs it for the same reason: the original push's
    `company_name` field, not just its 4 custom variables). `company` is a
    record-reference field (`{target_record_id: ...}` entries, no `value`/
    `option`/`full_name`/`domain`/`email_address`), so this reads it raw
    the same way dispatch.py's own queue-build does, never through
    `Attio.value` (which resolves none of those keys and always returns
    `None` for a reference field)."""
    from .attio import Attio
    ref = (person.get("values") or {}).get("company") or []
    if not ref:
        return ""
    company_id = ref[0].get("target_record_id")
    if not company_id:
        return ""
    companies = attio.by_ids("companies", [company_id])
    comp = companies.get(company_id)
    return (Attio.value(comp, "name") or "") if comp is not None else ""


# -------------------------------------------------------------- dev overlay

DEV_OVERLAY_KEY = "dev/e2e/leads.json"  # the S3 key DEV_FIXTURES_OVERLAY_KEY names (W7's cal.py/chase.py read side)


def _dev_bucket() -> str:
    from . import chase
    return os.environ.get("INGEST_BUCKET") or chase.DEFAULT_BUCKET


def _s3_get_json(bucket: str, key: str):
    """`aws s3 cp s3://bucket/key -`, the same local-CLI read `chase.
    AwsCliStore.get` uses (no boto3 outside the Lambda). `None` for a
    missing key, never raised."""
    import subprocess
    r = subprocess.run(["aws", "s3", "cp", f"s3://{bucket}/{key}", "-"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        err = str(r.stderr or "")
        if any(s in err for s in ("404", "NoSuchKey", "Not Found", "does not exist")):
            return None
        raise RuntimeError(f"s3 read failed for {key}: {err.strip()[:200]}")
    return json.loads(r.stdout or "null")


def _s3_put_json(bucket: str, key: str, value) -> None:
    """`aws s3 cp <tmpfile> s3://bucket/key`. render-test is the one write
    path this module has to S3 at all (the rest of this module's writes
    go to the sheet, Attio or Smartlead); kept local to this function
    rather than added to `chase.AwsCliStore`, which is read-only by
    design (W7's file, never W5's to extend)."""
    import subprocess
    import tempfile
    data = json.dumps(value, indent=2, sort_keys=True) + "\n"
    fd, tmp_path = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        r = subprocess.run(["aws", "s3", "cp", tmp_path, f"s3://{bucket}/{key}"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"s3 write failed for {key}: {(r.stderr or '').strip()[:200]}")
    finally:
        os.unlink(tmp_path)


def write_dev_overlay_entry(entry: dict, *, getter=None, putter=None) -> dict:
    """Merges `entry` into the dev overlay doc by email (CONTEXT.md §3.14
    "render-test": `{email, first_name, last_name, title, level, company,
    send_vars, enrollment:{...}}`, merged by email) and writes the result
    back. `getter`/`putter` default to the real S3 read/write above;
    `--selftest` injects fakes so nothing here ever touches S3. Returns
    the new document, `{"leads": [...]}`, the same shape `dev_fixtures.py`
    reads for the OTHER (fast-reply) dev overlay."""
    getter = getter or (lambda: _s3_get_json(_dev_bucket(), DEV_OVERLAY_KEY))
    putter = putter or (lambda doc: _s3_put_json(_dev_bucket(), DEV_OVERLAY_KEY, doc))
    doc = getter() or {}
    leads = list(doc.get("leads") or [])
    email = str(entry.get("email") or "").strip().lower()
    leads = [L for L in leads if str(L.get("email") or "").strip().lower() != email]
    leads.append(entry)
    doc = {**doc, "leads": leads}
    putter(doc)
    return doc


def read_dev_overlay_entry(email: str, *, getter=None) -> dict | None:
    """The pair to `write_dev_overlay_entry`: looks up one entry by email
    (case-insensitive, the same normalization the write side merges on).
    `getter` defaults to the real S3 read; `--selftest` injects a fake.
    `None` when the overlay doc, or this email in it, isn't there (the
    `--email --env dev` form of `unpush`, F15.9, has no Attio person to
    fall back to)."""
    getter = getter or (lambda: _s3_get_json(_dev_bucket(), DEV_OVERLAY_KEY))
    doc = getter() or {}
    wanted = str(email or "").strip().lower()
    for entry in doc.get("leads") or []:
        if str(entry.get("email") or "").strip().lower() == wanted:
            return entry
    return None


# --------------------------------------------------------------------- readback

@dataclass(frozen=True)
class ReadbackRow:
    email: str
    campaign: str
    paused_field: str | None
    fields_equal: dict[str, bool]
    luka_edit: bool
    # The lead's ACTUAL custom-field key count and any `_`-prefixed keys
    # among them, read off the real Smartlead lead (never assumed).
    # Defaults match a clean push (exactly the 4 required keys, no `_`
    # keys) so every existing call site that doesn't pass these stays
    # correct; a caller that CAN see a stray key (readback, render-test,
    # inspect --lead) passes the real count so a lead holding e.g.
    # `_hook_id`/`_magnet_id` plus an extra key is never reported equal.
    key_count: int = len(REQUIRED_VARS)
    underscore_keys: tuple[str, ...] = ()

    @property
    def row_all_equal(self) -> bool:
        """CONTEXT.md §3.11/§3.14: "Exactly 4 custom keys … no `_` keys"
        AND every required field equal — not just the 4 required fields
        on their own, which is all `fields_equal` ever checked. A lead
        holding `_hook_id`/`_magnet_id` plus an extra key fails here even
        when its 4 required fields read back equal."""
        return (not self.paused_field and self.key_count == len(REQUIRED_VARS)
                and not self.underscore_keys
                and all(self.fields_equal.get(k, False) for k in REQUIRED_VARS))


def fields_equal(expected: dict, actual_custom_fields: dict) -> dict[str, bool]:
    """`subject_1` compared raw; `email_1`/`email_2`/`email_3` compared
    after `html_field` (what actually lands on Smartlead, per DS-4)."""
    out = {}
    for key in REQUIRED_VARS:
        want = expected.get(key, "")
        got = actual_custom_fields.get(key, "")
        want_rendered = want if key == "subject_1" else html_field(want)
        out[key] = (want_rendered == got)
    return out


# The enrollment outcome dispatch writes on a read-back pause
# (`sales_send.PAUSED`, pinned here: this module never imports it at load).
_PAUSED_OUTCOME = "Paused"

_READBACK_LABELS = {"subject_1": "subject", "email_1": "email_1",
                    "email_2": "email_2", "email_3": "email_3"}


def _row_keys(actual_custom_fields: dict) -> tuple[int, tuple[str, ...]]:
    """`(key_count, underscore_keys)` off a lead's REAL `custom_fields`
    dict, for `ReadbackRow`'s key check (CONTEXT.md §3.11 "Exactly 4
    custom keys … no `_` keys")."""
    keys = list((actual_custom_fields or {}).keys())
    return len(keys), tuple(sorted(k for k in keys if str(k).startswith("_")))


def format_readback_line(row: ReadbackRow) -> str:
    """CONTEXT.md §3.14 "readback": criteria grep the frozen substring
    `keys 4 · subject equal · email_1 equal · email_2 equal · email_3
    equal · _keys none` byte for byte, so that exact line prints ONLY
    when the row really is all-equal (`row.row_all_equal`); any other
    case names which field(s) differ and the real key count/`_` keys
    instead of silently repeating the frozen text with the wrong label
    style (the old bug printed Python's `True`/`False` here, which never
    matches the grepped substring either way)."""
    if row.paused_field:
        return f"{row.email} · {row.campaign} · paused · {row.paused_field}"
    if row.row_all_equal:
        parts = [row.email, row.campaign, "keys 4"]
        for key in REQUIRED_VARS:
            parts.append(f"{_READBACK_LABELS[key]} equal")
        parts.append("_keys none")
        parts.append(f"luka_edit: {'yes' if row.luka_edit else 'no'}")
        return " · ".join(parts)
    parts = [row.email, row.campaign, f"keys {row.key_count}"]
    for key in REQUIRED_VARS:
        ok = row.fields_equal.get(key, False)
        parts.append(f"{_READBACK_LABELS[key]} {'equal' if ok else 'differs'}")
    parts.append(f"_keys {','.join(row.underscore_keys)}" if row.underscore_keys else "_keys none")
    parts.append(f"luka_edit: {'yes' if row.luka_edit else 'no'}")
    return " · ".join(parts)


def readback_all_equal(rows: list[ReadbackRow], *, not_pushed: int, unpushed: int,
                       enrolled_not_in_smartlead: int, in_smartlead_not_in_report: int,
                       paused: int = 0) -> bool:
    """CONTEXT.md §3.14's definition, verbatim: at least one lead line,
    every line equal (no paused field, exactly 4 keys, no `_` keys, and
    every required var equal), and the LAST THREE counts (paused,
    enrolled-not-in-Smartlead, in-Smartlead-not-in-report) 0. `not_pushed`
    AND `unpushed` are both information only (prd-full: "not pushed and
    unpushed are information only") — a rejected/held pick or a lead
    someone has since unpushed is expected and reported separately, never
    a reason to block `activate` forever."""
    if not rows:
        return False
    if paused or enrolled_not_in_smartlead or in_smartlead_not_in_report:
        return False
    return all(r.row_all_equal for r in rows)


def _runs_dir() -> str:
    return os.path.join(os.path.dirname(__file__), "runs")


def find_dispatch_reports(batch: str, runs_dir: str | None = None) -> list[str]:
    """Every applied dispatch report of `batch`, oldest first: exactly
    W4's `report.all('dispatch', batch)` (CONTEXT.md §3.14 "readback":
    "cross-checked against `report.all('dispatch', B)`"), so the label
    stem rules (`<B>-dispatch`, `-retry`, `-N`; never `-dry`/`-dry-check`)
    and the `started` ordering live in one place. `runs_dir` is the
    directory seam `--selftest` injects."""
    from . import report as _report
    return _report.all("dispatch", batch, directory=runs_dir or _runs_dir())


def _report_per_lead(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    return ((doc.get("report") or {}).get("per_lead") or {})


def per_lead_sends_for_batch(batch: str, runs_dir: str | None = None) -> list[dict]:
    """The union of every applied dispatch report's `report.per_lead.sends`
    for `batch`, deduped by `record_id` (the newest report's entry wins,
    reports are read oldest to newest, so a later dict.update overwrites)."""
    by_record: dict[str, dict] = {}
    for path in find_dispatch_reports(batch, runs_dir):
        for send in _report_per_lead(path).get("sends") or []:
            rid = send.get("record_id")
            if rid:
                by_record[rid] = send
    return list(by_record.values())


def per_lead_paused_for_batch(batch: str, runs_dir: str | None = None) -> list[dict]:
    """The union of every applied dispatch report's `report.per_lead.paused`
    (`[{email, field}]`, CONTEXT.md §3.14 "Persisted fields") for `batch`,
    deduped by lowercased email, newest report wins. Dispatch puts a lead
    its per-push read-back paused HERE and never in `sends`, so READBACK
    reads both lists to know every lead the batch put on Smartlead."""
    by_email: dict[str, dict] = {}
    for path in find_dispatch_reports(batch, runs_dir):
        for p in _report_per_lead(path).get("paused") or []:
            email = str(p.get("email") or "").strip().lower()
            if email:
                by_email[email] = p
    return list(by_email.values())


def _planner_runs_dir() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "planner", "runs")


def _research_runs_dir() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "research", "runs")


def _final_plan_paths(batch: str, runs_dir: str | None = None) -> list[str]:
    """Every `<date>-<batch>-final-plan.json` for this batch (there is
    normally exactly one; a glob tolerates more without guessing which,
    the newest path wins). Best-effort local read, same spirit as
    `find_dispatch_reports`: `[]`, never a crash, when no plan file is
    found (a batch dispatched off an older format, or whose plan file
    has since moved, still gets the per-send readback rows below; it
    only loses the 3 extra counts this enumerates)."""
    runs_dir = runs_dir or _planner_runs_dir()
    # Anchored to the FULL label: `<YYYY-MM-DD>-<batch>-final-plan.json`.
    # An unanchored `*-b1-final-plan.json` also matched `...-cursor-oct23a-
    # b1-final-plan.json`, another round's batch.
    name_re = re.compile(rf"^\d{{4}}-\d{{2}}-\d{{2}}-{re.escape(batch)}-final-plan\.json$")
    try:
        names = os.listdir(runs_dir)
    except OSError:
        return []
    return sorted(os.path.join(runs_dir, n) for n in names if name_re.match(n))


def _is_magnet_pick(pick: dict, campaign_name: str) -> bool:
    """A sales hook x magnet pick: an Email pick on a `.../magnet` row
    (the same test `approve_drafts.is_per_lead_pick` runs, mirrored here
    rather than imported: that script, not this package, owns it)."""
    try:
        from . import sales_send
        return pick.get("use_case") == sales_send.MAGNET_TOKEN or sales_send.is_magnet_campaign(
            campaign_name)
    except ImportError:
        return (pick.get("use_case") == "magnet"
               or str(campaign_name or "").split("/")[-1].strip().lower() == "magnet")


def per_lead_picks_for_batch(batch: str, runs_dir: str | None = None) -> list[dict]:
    """`[{record_id, email, campaign_name}]` for every per-lead pick in
    this batch's final plan (CONTEXT.md §3.14 "readback": "enumerates
    from the systems: persons with send_vars `_batch` == B and a magnet
    `_campaign`"). The final plan is where every pick for a batch is
    listed, independent of whether a dispatch report or an Attio
    enrollment exists for it yet, so this is the ONE source wide enough
    to ever notice a pick that was rejected before it could reach either
    system (`not_pushed`) or one Smartlead has but no report claims
    (`in_smartlead_not_in_report`); `per_lead_sends_for_batch` alone can
    only ever see picks a report already lists."""
    paths = _final_plan_paths(batch, runs_dir)
    if not paths:
        return []
    with open(paths[-1], encoding="utf-8") as f:
        plan = json.load(f)
    names: dict = {}
    for g in (plan.get("allocation") or {}).get("groups") or []:
        for row in g.get("rows") or []:
            if row.get("row") is not None:
                names[row["row"]] = row.get("name")
    out = []
    for pick in plan.get("picks") or []:
        if pick.get("channel") != "Email":
            continue
        campaign_name = names.get(pick.get("campaign_row")) or ""
        if not _is_magnet_pick(pick, campaign_name):
            continue
        out.append({"record_id": pick.get("record_id"), "email": pick.get("email") or "",
                   "campaign_name": campaign_name})
    return out


def classify_extra_readback_entry(*, has_enrollment: bool, on_smartlead: bool) -> str:
    """PURE: one of the 3 buckets CONTEXT.md §3.14 "readback" names for a
    per-lead pick that never showed up among any report's own
    `per_lead.sends` (the caller only ever builds these for such a pick;
    `_readback_batch`'s own per-send loop already covers every pick a
    report DOES list, so there is no "in a report" branch to check here
    at all). First true wins: found live on Smartlead right now ->
    `in_smartlead_not_in_report` (Smartlead has it, no report claims it);
    else Attio still carries a non-'Never sent' enrollment for it ->
    `enrolled_not_in_smartlead` (the two systems disagree about whether
    this lead sent); neither -> `not_pushed` (rejected, still held, or
    simply never reached: information only, F15.15, never a reason to
    block activate)."""
    if on_smartlead:
        return "in_smartlead_not_in_report"
    if has_enrollment:
        return "enrolled_not_in_smartlead"
    return "not_pushed"


def extra_readback_counts(entries: list[dict]) -> dict[str, int]:
    """PURE: `entries` = `[{has_enrollment, on_smartlead}]`, one per
    per-lead pick NOT already covered by a report's `per_lead.sends`.
    Counts by bucket (`classify_extra_readback_entry`); the live caller
    (`_readback_batch`) builds `entries` off Attio/Smartlead, selftest
    calls this directly with fixtures."""
    counts = {"not_pushed": 0, "enrolled_not_in_smartlead": 0, "in_smartlead_not_in_report": 0}
    for e in entries:
        counts[classify_extra_readback_entry(**e)] += 1
    return counts


def cmd_readback(args) -> int:
    if args.email:
        return _readback_one_email(args)
    return _readback_batch(args)


def _today_iso() -> str:
    """UTC today, the same shape `events._today()` writes onto
    `ended_date` (copied rather than importing that large module for one
    line)."""
    return datetime.now(timezone.utc).date().isoformat()


def _norm_text(text: str | None) -> str:
    """Line endings and trailing spaces never count as a change (the same
    rule `review._norm` applies), copied locally rather than importing
    W4's `review.py` for one private helper."""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    return "\n".join(line.rstrip() for line in lines).strip()


def detect_luka_edit(review_email_text: str, send_vars: dict) -> bool:
    """True when Luka's stored `review_email` no longer matches what the
    system itself rendered into `send_vars`'s own `subject_1`/`email_1`
    (RV-1, CONTEXT.md §3.14 "Review render v2": "Luka edited ... parsed
    stored review_email != send_vars subject_1/email_1"). `send_vars`
    carrying neither key at all (nothing rendered yet, e.g. a fixture
    built by hand) reads as no edit, never a guess."""
    if send_vars.get("subject_1") is None and send_vars.get("email_1") is None:
        return False
    parsed = parse_review_email_fallback(review_email_text)
    if parsed is None:
        return False
    subject, body = parsed
    return (_norm_text(subject) != _norm_text(send_vars.get("subject_1") or "")
           or _norm_text(body) != _norm_text(send_vars.get("email_1") or ""))


def _attio_send_vars_and_review(attio, record_id: str | None) -> tuple[dict, str]:
    """`(send_vars, review_email_text)` for one Attio person by record id,
    `({}, "")` when the id is missing or the record can't be found."""
    if not record_id:
        return {}, ""
    from .attio import Attio
    people = attio.by_ids("people", [record_id])
    person = people.get(record_id)
    if person is None:
        return {}, ""
    send_vars_raw = Attio.value(person, "send_vars") or "{}"
    send_vars = json.loads(send_vars_raw) if isinstance(send_vars_raw, str) else (send_vars_raw or {})
    review_email_text = Attio.value(person, "review_email") or ""
    return send_vars, review_email_text


def _readback_one_email(args) -> int:
    provider = _provider(args.env, apply=False)
    if args.env == "dev" and canary.is_e2e(args.email):
        # Same overlay fallback `_unpush_one_dev` uses (verifier finding
        # 2a): an e2e seed render-test pushed has no Attio person at all
        # (render-test refuses any address that IS one), so there is
        # nothing for the Attio lookup below to resolve. `send_vars` and
        # `review_email` come from the dev overlay doc `render-test
        # --apply` wrote instead.
        entry = read_dev_overlay_entry(args.email)
        if entry is None:
            print(f"{args.email} · no dev overlay entry")
            return 1
        enr = entry.get("enrollment") or {}
        send_vars = entry.get("send_vars") or {}
        review_email_text = entry.get("review_email", "")
        campaign_name = enr.get("campaign_name", "")
        cid = enr.get("smartlead_campaign_id")
    else:
        attio = _attio_client(apply=False)
        from .attio import Attio
        people = attio.query("people", filter={"email_addresses": args.email})
        if not people:
            print(f"{args.email} · not an Attio person")
            return 1
        person = people[0]
        send_vars_raw = Attio.value(person, "send_vars") or "{}"
        send_vars = json.loads(send_vars_raw) if isinstance(send_vars_raw, str) else (send_vars_raw or {})
        review_email_text = Attio.value(person, "review_email") or ""
        campaign_name = send_vars.get("_campaign", "")
        ids_by_name = _campaign_ids(args.env)
        cid = ids_by_name.get(campaign_name)
    if cid is None:
        print(f"{args.email} · {campaign_name or '(no _campaign)'} · not a magnet campaign")
        return 1
    lead_id = provider._resolve_lead_id(args.email)
    if lead_id is None:
        print(f"{args.email} · {campaign_name} · not pushed (rejected or held)")
        return 1
    # Expected is `per_lead_vars(review_email, send_vars)`, the SAME text
    # that actually went out (subject_1/email_1 from the approved,
    # possibly-Luka-edited review_email; email_2/email_3 from send_vars),
    # never `send_vars` compared on its own (CONTEXT.md §3.14: "It should
    # enumerate from Attio send_vars plus review_email as the contract
    # says").
    try:
        expected = per_lead_vars(review_email_text, send_vars)
    except ValueError:
        expected = {k: (send_vars.get(k) or "") for k in REQUIRED_VARS}
    actual = _lead_custom_fields(provider, args.email)
    key_count, underscore_keys = _row_keys(actual or {})
    row = ReadbackRow(email=args.email, campaign=campaign_name, paused_field=None,
                      fields_equal=fields_equal(expected, actual or {}),
                      luka_edit=detect_luka_edit(review_email_text, send_vars),
                      key_count=key_count, underscore_keys=underscore_keys)
    print(format_readback_line(row))
    return 0


def _lead_custom_fields(provider, email: str) -> dict | None:
    resp = provider._request("GET", "/leads/", params={"email": email})
    from .smartlead import _lead_row_from_response
    row = _lead_row_from_response(resp)
    return (row or {}).get("custom_fields") if row else None


def _magnet_names(env: str) -> tuple[str, ...]:
    """The campaign names READBACK treats as "the 4 magnet campaigns" in
    `env` (dev: the `dev-e2e/` names)."""
    return DEV_CAMPAIGN_NAMES if env == "dev" else PROD_CAMPAIGN_NAMES


def _in_magnet_campaigns(provider, email: str, magnet_cids: set[str]) -> bool:
    """True when Smartlead lists `email` as a lead of one of the magnet
    campaigns (CONTEXT.md §3.14 "readback": "Smartlead's leads there").
    Never the global `GET /leads/?email=` alone: a person who is a lead
    in a legacy or another lane's campaign is not "in Smartlead" here."""
    if not email or not magnet_cids:
        return False
    held = provider.campaigns_holding([email]) or {}
    return bool(set(held.get(email.strip().lower()) or ()) & magnet_cids)


def _readback_compare(provider, attio, *, email: str, campaign: str, record_id: str | None,
                      cid: str | None, fallback_subject: str = "") -> tuple[str, ReadbackRow | None]:
    """One lead's READBACK verdict: `("row", ReadbackRow)` for a lead on
    Smartlead (equal or not), `("unpushed", None)` for a lead `unpush` took
    off (enrollment outcome Never sent: information only, F15.15), or
    `("paused", ReadbackRow)` with field `not_found` for a lead missing from
    Smartlead any other way (blocks)."""
    from .attio import Attio
    send_vars, review_email_text = _attio_send_vars_and_review(attio, record_id)
    try:
        expected = per_lead_vars(review_email_text, send_vars)
    except ValueError:
        # No Attio record (deleted?), or review_email doesn't parse: the
        # frozen `per_lead.sends` shape carries only `subject_1`.
        expected = {"subject_1": fallback_subject, "email_1": "", "email_2": "", "email_3": ""}
    actual = _lead_custom_fields(provider, email) if email else None
    if actual is None:
        # Told apart by the enrollment's own outcome, read live, never
        # guessed from the mere absence of a Smartlead lead.
        enrollment = _find_enrollment(attio, record_id, cid) if record_id and cid else None
        outcome = Attio.value(enrollment, "outcome") if enrollment else None
        if outcome == account_state.NEVER_SENT_OUTCOME:
            return "unpushed", None
        return "paused", ReadbackRow(email=email, campaign=campaign, paused_field="not_found",
                                     fields_equal={}, luka_edit=False)
    key_count, underscore_keys = _row_keys(actual)
    return "row", ReadbackRow(email=email, campaign=campaign, paused_field=None,
                              fields_equal=fields_equal(expected, actual),
                              luka_edit=detect_luka_edit(review_email_text, send_vars),
                              key_count=key_count, underscore_keys=underscore_keys)


def _readback_batch(args) -> int:
    from .attio import Attio
    attio = _attio_client(apply=False)
    sends = per_lead_sends_for_batch(args.batch)
    paused_entries = per_lead_paused_for_batch(args.batch)
    picks = per_lead_picks_for_batch(args.batch)
    picks_by_email = {str(p.get("email") or "").strip().lower(): p for p in picks if p.get("email")}
    sent_record_ids = {s.get("record_id") for s in sends if s.get("record_id")}
    sent_emails = {str(s.get("email") or "").strip().lower() for s in sends}
    provider = _provider(args.env, apply=False)
    cids_by_name = _campaign_ids(args.env)
    magnet_cids = {cids_by_name[n] for n in _magnet_names(args.env) if n in cids_by_name}
    rows: list[ReadbackRow] = []
    lines: list[str] = []
    paused = 0
    unpushed = 0

    def take(email: str, campaign: str, verdict: str, row: ReadbackRow | None) -> None:
        nonlocal paused, unpushed
        if verdict == "unpushed":
            unpushed += 1
            lines.append(f"{email} · {campaign} · unpushed (Never sent)")
            return
        rows.append(row)
        if verdict == "paused":
            paused += 1
        lines.append(format_readback_line(row))

    for send in sends:
        email = send.get("email", "")
        campaign = send.get("campaign", "")
        verdict, row = _readback_compare(provider, attio, email=email, campaign=campaign,
                                         record_id=send.get("record_id"),
                                         cid=send.get("campaign_id"),
                                         fallback_subject=send.get("subject_1", ""))
        take(email, campaign, verdict, row)
    # Leads dispatch's own per-push read-back paused (`per_lead.paused`,
    # never in `sends`): pushed and enrolled, so they are this batch's
    # leads too. While the enrollment outcome is still `Paused` the lead
    # prints `paused · <field>` and counts in `paused` (F15.15: blocks
    # until fixed or pulled); once `unpush --fix --resume` set it back,
    # it reads back like any other lead.
    covered_ids = set(sent_record_ids)
    for pe in paused_entries:
        email = str(pe.get("email") or "").strip()
        if not email or email.lower() in sent_emails:
            continue  # a later rerun pushed it again: the sends loop has it
        pick = picks_by_email.get(email.lower()) or {}
        rid = pick.get("record_id")
        if not rid:
            found = attio.query("people", filter={"email_addresses": email}) or []
            rid = Attio.record_id(found[0]) if found else None
        if rid in sent_record_ids:
            continue
        if rid:
            covered_ids.add(rid)
        send_vars, _ = _attio_send_vars_and_review(attio, rid)
        campaign = send_vars.get("_campaign") or pick.get("campaign_name") or ""
        cid = cids_by_name.get(campaign)
        enrollment = _find_enrollment(attio, rid, cid) if rid and cid else None
        outcome = Attio.value(enrollment, "outcome") if enrollment else None
        if outcome == account_state.NEVER_SENT_OUTCOME:
            take(email, campaign, "unpushed", None)
        elif outcome is None or outcome == _PAUSED_OUTCOME:
            take(email, campaign, "paused",
                 ReadbackRow(email=email, campaign=campaign,
                             paused_field=str(pe.get("field") or "unreadable"),
                             fields_equal={}, luka_edit=False))
        else:
            verdict, row = _readback_compare(provider, attio, email=email, campaign=campaign,
                                             record_id=rid, cid=cid)
            take(email, campaign, verdict, row)
    for line in lines:
        print(line)
    # `not_pushed`/`enrolled_not_in_smartlead`/`in_smartlead_not_in_report`
    # (CONTEXT.md §3.14): every per-lead pick of this batch no report lists
    # (neither in `sends` nor in `paused`), read off the final plan, the
    # one source wide enough to see a pick rejected before any report.
    extra_entries = []
    for pick in picks:
        rid = pick.get("record_id")
        if not rid or rid in covered_ids:
            continue
        cid = cids_by_name.get(pick.get("campaign_name", ""))
        enrollment = _find_enrollment(attio, rid, cid) if cid else None
        has_enrollment = (enrollment is not None
                         and Attio.value(enrollment, "outcome") != account_state.NEVER_SENT_OUTCOME)
        on_smartlead = _in_magnet_campaigns(provider, pick.get("email") or "", magnet_cids)
        extra_entries.append({"has_enrollment": has_enrollment, "on_smartlead": on_smartlead})
    extra = extra_readback_counts(extra_entries)
    all_equal = readback_all_equal(
        rows, not_pushed=extra["not_pushed"], unpushed=unpushed, paused=paused,
        enrolled_not_in_smartlead=extra["enrolled_not_in_smartlead"],
        in_smartlead_not_in_report=extra["in_smartlead_not_in_report"])
    if extra_entries and not magnet_cids:
        # No magnet campaign id resolved: the 3 extra counts could not be
        # checked against Smartlead, so "all equal" is never claimed.
        print("magnet campaign ids unreadable: the extra counts are unverified", file=sys.stderr)
        all_equal = False
    print(f"not pushed (rejected or held): {extra['not_pushed']}")
    print(f"unpushed (Never sent): {unpushed}")
    print(f"paused: {paused}")
    print(f"enrolled, not in Smartlead: {extra['enrolled_not_in_smartlead']}")
    print(f"in Smartlead, not in any report: {extra['in_smartlead_not_in_report']}")
    print(f"READBACK {args.batch}: {'all equal' if all_equal else 'NOT all equal'}")
    return 0 if all_equal else 1


# ----------------------------------------------------------------------- unpush

def cmd_unpush(args) -> int:
    email_arg = getattr(args, "email", None)
    env = getattr(args, "env", "prod") or "prod"
    if email_arg:
        # The dev-overlay form (CONTEXT.md §3.14 "unpush": "and --email E
        # --env dev", F15.9): an e2e seed render-test pushed has no Attio
        # person to look its campaign up on (render-test refuses any
        # address that IS one), so there is nothing for `--batch`/`--lead`
        # to resolve through Attio. `--batch`/`--lead` stay unused for
        # this form.
        if env != "dev":
            print("REFUSED: unpush --email is a dev-only form; pass --env dev",
                  file=sys.stderr)
            return 2
        if args.batch or args.lead:
            print("REFUSED: pass exactly one of --batch, --lead, --email",
                  file=sys.stderr)
            return 2
        provider = _provider("dev", apply=args.apply)
        return 0 if _unpush_one_dev(args, email_arg, provider) else 2
    attio = _attio_client(apply=args.apply)
    provider = _provider(env, apply=args.apply)
    emails = [args.lead] if args.lead else [s.get("email") for s in
                                            per_lead_sends_for_batch(args.batch)]
    emails = [e for e in emails if e]
    if not emails:
        print(f"unpush: no leads found for batch {args.batch!r}" if not args.lead
              else f"unpush: {args.lead} not found in batch {args.batch!r}", file=sys.stderr)
        return 2
    ids_by_name = _campaign_ids(env)
    ok = True
    for email in emails:
        ok = _unpush_one(args, email, provider, attio, ids_by_name) and ok
    return 0 if ok else 2


def _unpush_one_dev(args, email: str, provider) -> bool:
    """The `--email E --env dev` form (and the `--lead <e2e seed> --env
    dev` fallback `_unpush_one` hands off here, F15.11/F15.9): reads the
    dev overlay entry `render-test --apply` wrote instead of querying
    Attio (there is no Attio person for an e2e seed, and so no
    enrollment row either), then runs the SAME "no SENT row" live check,
    delete/fix shape and `--fix --resume` resume path `_unpush_one` runs
    for a real lead, against the overlay's own `enrollment` dict in
    place of an Attio enrollment row. `True` unless this hit a
    `REFUSED:` line."""
    entry = read_dev_overlay_entry(email)
    if entry is None:
        print(f"{email} · no dev overlay entry, skipped")
        return True
    enr = entry.get("enrollment") or {}
    campaign_name = enr.get("campaign_name", "")
    cid = enr.get("smartlead_campaign_id")
    if not cid:
        print(f"{email} · {campaign_name or '(no campaign)'} · not a magnet campaign, skipped")
        return True
    if not campaign_name.startswith("dev-e2e/"):
        # Verifier LOW: nothing else fenced this form to the dev-e2e/
        # names `_campaign_ids('dev')` ever hands out; the overlay entry
        # is trusted data this module itself wrote, but it should never
        # be able to point `unpush --email --env dev` at a name outside
        # the dev-e2e/ namespace.
        print(f"REFUSED: {campaign_name} is not a dev-e2e/ campaign; this form only "
              f"touches dev-e2e/ campaigns", file=sys.stderr)
        return False
    outcome = enr.get("outcome")
    resuming_paused = args.fix and args.resume and outcome == "Paused"
    if args.fix and not args.resume and outcome == "Paused":
        print(f"REFUSED: {email} is read-back-paused (outcome 'Paused'); --fix alone "
              f"would re-add it live on Smartlead while the overlay still reads Paused. "
              f"Pass --fix --resume.", file=sys.stderr)
        return False
    c = provider.campaign(cid)
    is_active = bool(c) and c.status == "active"
    if is_active and not args.active_ok and not resuming_paused:
        print(f"REFUSED: {campaign_name} is ACTIVE; pass --active-ok (or --fix --resume "
              f"on a read-back-paused lead)", file=sys.stderr)
        return False
    if args.fix and args.resume and not resuming_paused:
        print(f"REFUSED: {email} is not read-back-paused (outcome {outcome!r}); "
              f"--fix --resume only resumes a lead push:readback_paused left Paused",
              file=sys.stderr)
        return False
    lead_id = provider._resolve_lead_id(email)
    # Unconditional, same as `_unpush_one` (CONTEXT.md §3.14 "unpush": the
    # 2026-10-26 ruling only accepts the small send window a lead can
    # have slipped through before a pause was noticed; it never exempts
    # `--fix --resume` from the check).
    if _refuse_if_already_sent(email, campaign_name, outcome=outcome,
                               provider=provider, cid=cid, lead_id=lead_id):
        return False
    if not args.fix:
        print(f"{'would delete' if not args.apply else 'deleting (removed)'} {email} from "
              f"{campaign_name}; overlay enrollment -> Never sent")
        if args.apply:
            provider.delete_lead(cid, email)
            write_dev_overlay_entry({**entry, "enrollment":
                                     {**enr, "outcome": account_state.NEVER_SENT_OUTCOME}})
        return True
    send_vars = entry.get("send_vars") or {}
    review_email = entry.get("review_email", "")
    try:
        cv = per_lead_vars(review_email, send_vars)
    except ValueError as e:
        print(f"{email} · REFUSED: {e}", file=sys.stderr)
        return False
    print(f"{'would rewrite' if not args.apply else 'rewriting'} the 4 fields for {email} "
          f"on {campaign_name}" + (" and resume" if args.resume else ""))
    if not args.apply:
        return True
    provider.delete_lead(cid, email)
    provider.add_lead(cid, {"email": email, "first_name": entry.get("first_name", ""),
                            "last_name": entry.get("last_name", ""),
                            "company_name": entry.get("company", ""), "custom_variables": cv})
    actual = _lead_custom_fields(provider, email) or {}
    eq = fields_equal(cv, actual)
    if not all(eq.values()):
        print(f"{email} · REFUSED: read-back after --fix still mismatched: "
              f"{[k for k, v in eq.items() if not v]}", file=sys.stderr)
        return False
    if args.resume:
        provider.resume_lead(cid, email)
        write_dev_overlay_entry({**entry, "enrollment": {**enr, "outcome": "Active"}})
    print(f"{email} · fixed and read back equal" + (" · resumed" if args.resume else ""))
    return True


def _find_enrollment(attio, person_id: str, cid: str) -> dict | None:
    """The `campaign_enrollments` row for this person on this campaign,
    the same server-side-filtered-by-person, matched-by-id way `events.
    EventSink.open_enrollment` already looks one up (never a page of all
    37k rows)."""
    from .attio import Attio
    rows = attio.query("campaign_enrollments",
                       {"person": {"target_record_id": person_id}}, limit=50)
    for row in rows:
        if str(Attio.value(row, "smartlead_campaign_id") or "") == str(cid):
            return row
    return None


# Outcomes that can only exist once at least one step actually sent. A
# cheap first check before any Smartlead call: an enrollment still
# sitting at a bare "Active" has had nothing REPORTED happen to it since
# dispatch wrote it, while any of these means a real send already landed
# and was later followed by a reply, bounce or unsubscribe.
_IMPLIES_SENT_OUTCOMES = frozenset({
    "Completed - no reply", "Replied - positive", "Replied - negative",
    "Bounced", "Unsubscribed", "Meeting booked",
})


def _message_history(provider, cid: str, lead_id: str) -> list[dict]:
    """`GET /campaigns/{cid}/leads/{lead_id}/message-history`, the same
    endpoint dev_relay.py and inbox_check.py already read for their own
    reply-matching (never a page of the lead's custom fields). Returns
    `[]` on any shape Smartlead might send back for "nothing sent yet",
    but RAISES on a request error (`SmartleadError` after retries, a
    network error, …): a read failure here must never turn into a false
    "safe to touch" by quietly reporting an empty, assumed-clean history.
    `_refuse_if_already_sent` is the one caller and converts this into a
    REFUSAL, never a crash of the whole batch."""
    resp = provider._request("GET", f"/campaigns/{cid}/leads/{lead_id}/message-history")
    rows = resp.get("history") if isinstance(resp, dict) else resp
    return [r for r in rows or [] if isinstance(r, dict)]


def _has_sent_row(provider, cid: str, lead_id: str | None) -> bool:
    """True once ANY step of this lead's sequence on this campaign has
    actually gone out (CONTEXT.md §3.14 "unpush": "only touches leads
    whose message history has no SENT row"), read from Smartlead's own
    message history, never approximated from the Attio enrollment outcome
    alone: an enrollment can still read bare "Active" after step 1 has
    already sent (the outcome only changes on a reply, bounce or
    unsubscribe), which is exactly the gap an outcome-only proxy misses.
    `lead_id=None` (nothing on Smartlead to have sent anything) is
    False."""
    if lead_id is None:
        return False
    return any(str(r.get("type") or "").upper() == "SENT"
              for r in _message_history(provider, cid, lead_id))


def _refuse_if_already_sent(email: str, campaign_name: str, *, outcome, provider, cid,
                            lead_id) -> bool:
    """Both signals, either one enough: the cheap outcome proxy, or (CONTEXT.md
    §3.14 "unpush": "only touches leads whose message history has no SENT
    row") Smartlead's own message history, read live. Applies whether or
    not `--fix` was passed: a repair is still a delete-then-re-add
    (`SmartleadProvider.delete_lead`'s own docstring), which restarts the
    sequence exactly as a bare unpush would, so a lead that already sent
    is no safer to "fix" than to pull. Prints the refusal and returns
    True (caller returns False) when either signal fires. A read failure
    on the live message-history call is a THIRD signal that refuses,
    never a false "safe to touch" (`_message_history`'s own docstring):
    this is the one place that error can surface, since every other
    caller only reaches Smartlead through this function."""
    if outcome in _IMPLIES_SENT_OUTCOMES:
        print(f"REFUSED: {email} · {campaign_name} · a message has already sent "
              f"(outcome {outcome!r}); unpush only touches leads with no SENT row",
              file=sys.stderr)
        return True
    try:
        sent = _has_sent_row(provider, cid, lead_id)
    except Exception as e:
        print(f"REFUSED: {email} · {campaign_name} · could not read Smartlead's "
              f"message history ({e}); unpush refuses rather than risk a false "
              f"safe-to-touch", file=sys.stderr)
        return True
    if sent:
        print(f"REFUSED: {email} · {campaign_name} · a message has already sent "
              f"(outcome {outcome!r}); unpush only touches leads with no SENT row",
              file=sys.stderr)
        return True
    return False


def _unpush_one(args, email: str, provider, attio, ids_by_name: dict[str, str]) -> bool:
    """`True` unless this lead hit a `REFUSED:` line (a skip, printed
    without that prefix, is not a failure: the lead just doesn't apply).
    `cmd_unpush` ANDs this across the batch so a refusal is never silently
    exit 0."""
    from .attio import Attio
    people = attio.query("people", filter={"email_addresses": email})
    if not people:
        env = getattr(args, "env", "prod") or "prod"
        if env == "dev" and canary.is_e2e(email):
            # F15.11/F15.9: the PRD's `unpush --env dev --lead <e2e seed>
            # --fix --resume --apply` form. An e2e seed is never an Attio
            # person (render-test refuses any address that is one), so
            # `--lead`/`--batch` can never resolve one through Attio —
            # fall back to the SAME dev-overlay path `--email --env dev`
            # uses, rather than a no-op "not an Attio person, skipped".
            return _unpush_one_dev(args, email, provider)
        print(f"{email} · not an Attio person, skipped")
        return True
    person = people[0]
    person_id = ((person.get("id") or {}).get("record_id")) or ""
    send_vars_raw = Attio.value(person, "send_vars") or "{}"
    send_vars = json.loads(send_vars_raw) if isinstance(send_vars_raw, str) else (send_vars_raw or {})
    campaign_name = send_vars.get("_campaign", "")
    cid = ids_by_name.get(campaign_name)
    if cid is None:
        print(f"{email} · {campaign_name or '(no _campaign)'} · not a magnet campaign, skipped")
        return True
    enrollment = _find_enrollment(attio, person_id, cid) if person_id else None
    enrollment_id = (enrollment.get("id") or {}).get("record_id") if enrollment else None
    outcome = Attio.value(enrollment, "outcome") if enrollment else None
    lead_id = provider._resolve_lead_id(email)
    c = provider.campaign(cid)
    is_active = bool(c) and c.status == "active"
    resuming_paused = args.fix and args.resume and outcome == "Paused"
    if args.fix and not args.resume and outcome == "Paused":
        # `--fix` alone is a delete-then-re-add, which lands the lead back
        # on Smartlead live (unpaused): without `--resume` nothing sets
        # the Attio enrollment back from "Paused", so the two systems
        # would disagree about whether this lead is sending. The contract
        # (CONTEXT.md §3.14 "unpush") only ever resumes through `--fix
        # --resume`; this refuses the combination that would silently
        # desync the two instead.
        print(f"REFUSED: {email} is read-back-paused (outcome 'Paused'); --fix alone "
              f"would re-add it live on Smartlead while Attio still reads Paused. "
              f"Pass --fix --resume.", file=sys.stderr)
        return False
    # The "only leads with no SENT row" rule (CONTEXT.md §3.14 "unpush")
    # applies UNCONDITIONALLY, `--fix --resume` on a read-back-paused
    # lead included: `--fix` is still a delete-then-re-add
    # (`SmartleadProvider.delete_lead`'s own docstring), which restarts
    # the sequence exactly as a bare unpush would. "Paused" is a
    # pre-existing schema outcome any writer (Luka included) can set, not
    # proof the pause came from our own read-back-paused path, and the
    # 2026-10-26 ruling ("the small send window is accepted") only
    # accepts the window where step 1 already sent before the pause was
    # noticed, never a silent skip of the check. `resuming_paused` never
    # bypasses this; it only ever bypasses the ACTIVE-campaign refusal
    # below.
    if _refuse_if_already_sent(
            email, campaign_name, outcome=outcome, provider=provider, cid=cid, lead_id=lead_id):
        return False
    if is_active and not args.active_ok and not resuming_paused:
        print(f"REFUSED: {campaign_name} is ACTIVE; pass --active-ok (or --fix --resume "
              f"on a read-back-paused lead)", file=sys.stderr)
        return False
    if args.fix and args.resume and not resuming_paused:
        # `--fix --resume` only ever resumes a lead OUR OWN read-back
        # paused (CONTEXT.md §3.14: "checks that the lead was read-back-
        # paused before bypassing the ACTIVE refusal"); anything else
        # that happens to be ACTIVE still needs `--active-ok` above, and
        # anything PAUSED for some other reason is not this command's job.
        print(f"REFUSED: {email} is not read-back-paused (outcome {outcome!r}); "
              f"--fix --resume only resumes a lead push:readback_paused left Paused",
              file=sys.stderr)
        return False
    if not args.fix:
        print(f"{'would delete' if not args.apply else 'deleting'} {email} from {campaign_name}; "
              f"enrollment -> Never sent")
        if args.apply:
            provider.delete_lead(cid, email)
            if enrollment_id is not None:
                from . import dispatch
                attio.merge(dispatch.ENROLLMENTS, enrollment_id,
                           {"outcome": account_state.NEVER_SENT_OUTCOME,
                            "ended_date": _today_iso()})
        return True
    review_email = Attio.value(person, "review_email") or ""
    try:
        cv = per_lead_vars(review_email, send_vars)
    except ValueError as e:
        print(f"{email} · REFUSED: {e}", file=sys.stderr)
        return False
    print(f"{'would rewrite' if not args.apply else 'rewriting'} the 4 fields for {email} "
          f"on {campaign_name}" + (" and resume" if args.resume else ""))
    if not args.apply:
        return True
    from . import dispatch as _dispatch_mod
    first_name, last_name = _dispatch_mod._names(person)
    company_name = _person_company_name(attio, person)
    provider.delete_lead(cid, email)
    provider.add_lead(cid, {"email": email, "first_name": first_name, "last_name": last_name,
                            "company_name": company_name, "custom_variables": cv})
    actual = _lead_custom_fields(provider, email) or {}
    eq = fields_equal(cv, actual)
    if not all(eq.values()):
        print(f"{email} · REFUSED: read-back after --fix still mismatched: "
              f"{[k for k, v in eq.items() if not v]}", file=sys.stderr)
        return False
    if args.resume:
        provider.resume_lead(cid, email)
        if enrollment_id is not None:
            from . import dispatch
            attio.merge(dispatch.ENROLLMENTS, enrollment_id, {"outcome": "Active"})
    print(f"{email} · fixed and read back equal" + (" · resumed" if args.resume else ""))
    return True


# ------------------------------------------------------------------- set-magnet

_PAIR_LINE_RE = re.compile(r"(?mi)^Pair:[^\n]*$")
_SET_MAGNET_TOKEN_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")
_SET_MAGNET_TOKEN_NAMES = {"first_name": "first_name", "firstName": "first_name",
                          "firstname": "first_name", "company": "company",
                          "listing_name": "listing_name"}


def set_magnet_refusal(*, magnet_id: str, magnet_known: bool, already_sent: bool) -> str | None:
    """PURE: CONTEXT.md §3.14 "set-magnet" (F13.12, ruled 2026-10-26):
    "refuses a magnet id unknown to the config and a magnet already sent
    to that person." First true wins; `None` means clear to rewrite."""
    if not magnet_known:
        return f"REFUSED: magnet {magnet_id!r} is unknown to the outreach copy config"
    if already_sent:
        return f"REFUSED: magnet {magnet_id!r} was already sent to this person"
    return None


def rewrite_pair_line(review_email_text: str, new_pair_label: str) -> str:
    """PURE: rewrites ONLY the `Pair: ...` header line (CONTEXT.md §3.14
    "set-magnet": "rewrites the Pair: header line"). The Campaign/Verifier
    header lines, the Subject and the body are untouched byte for byte. A
    text with no `Pair:` line at all is returned unchanged: set-magnet
    never invents a header a render never wrote."""
    text = review_email_text or ""
    if not _PAIR_LINE_RE.search(text):
        return text
    return _PAIR_LINE_RE.sub(lambda _m: f"Pair: {new_pair_label}", text, count=1)


def set_magnet_pair_label(cfg, hook_id: str, magnet) -> str:
    """The frozen `pair_label` text (CONTEXT.md §3.6, `tools/planner/
    pairs.pair_label`, copied: this package never imports tools.planner):
    `'H1 Slow listing x 24 Get your listings leased quicker'`. A hook the
    config can't name falls back to its bare id."""
    hook = cfg.hook(hook_id) if cfg is not None and hasattr(cfg, "hook") else None
    hook_part = f"{hook.id} {hook.name}" if hook is not None else str(hook_id or "")
    return f"{hook_part} x {magnet.id} {magnet.name}"


def pair_line_of(review_email_text: str) -> str | None:
    """The current `Pair: ...` line's value, or `None` when there isn't
    one. Used only for the before/after print and selftest assertions."""
    m = _PAIR_LINE_RE.search(review_email_text or "")
    return m.group(0)[len("Pair:"):].strip() if m else None


def _fill_email23_fallback(text: str, values: dict) -> tuple[str, list[str]]:
    """The documented local fallback for `sales_send.build_send_vars`'s
    email_2/email_3 fill (CONTEXT.md §3.8: {{first_name}}, {{company}},
    {{listing_name}}, from `values` only), used only until that module is
    importable (same pattern as `per_lead_vars`'s own fallback)."""
    unfilled: list[str] = []

    def sub(m: re.Match) -> str:
        key = _SET_MAGNET_TOKEN_NAMES.get(m.group(1))
        value = str(values.get(key) or "").strip() if key else ""
        if value:
            return value
        if m.group(1) not in unfilled:
            unfilled.append(m.group(1))
        return m.group(0)

    return _SET_MAGNET_TOKEN_RE.sub(sub, str(text or "")), unfilled


def rewrite_send_vars_for_magnet(send_vars: dict, *, magnet, hook_id: str, config_version: str,
                                 values: dict) -> tuple[dict, list[str]]:
    """PURE: the new send_vars after a magnet swap (CONTEXT.md §3.14
    "set-magnet"): `_magnet_id` (and `_hook_id` when a new one is given)
    and `_config_version` are rewritten; email_2/email_3 are refilled from
    the NEW magnet's own templates. `subject_1`/`email_1` (the Subject and
    body Luka approved) and `_batch`/`_campaign` are pinned back from the
    ORIGINAL afterward, byte for byte ("Never touches the Subject or the
    body ... keeps _batch"), regardless of what the fill step did to
    them (`build_send_vars` only ever fills `{{first_name}}` into
    subject_1/email_1, a no-op on already-filled text, but this is pinned
    rather than relied on)."""
    sv = dict(send_vars or {})
    try:
        from . import sales_send
        new_sv, unfilled = sales_send.build_send_vars(
            campaign_name=sv.get("_campaign", ""), hook_id=hook_id, magnet_id=magnet.id,
            config_version=config_version, batch=sv.get("_batch", ""),
            subject_1=sv.get("subject_1", ""), email_1=sv.get("email_1", ""),
            email_2_template=magnet.email_2, email_3_template=magnet.email_3, values=values)
    except ImportError:
        e2, u1 = _fill_email23_fallback(magnet.email_2, values)
        e3, u2 = _fill_email23_fallback(magnet.email_3, values)
        new_sv = dict(sv)
        new_sv["email_2"], new_sv["email_3"] = e2, e3
        unfilled = u1 + u2
    new_sv["subject_1"] = sv.get("subject_1", "")
    new_sv["email_1"] = sv.get("email_1", "")
    new_sv["_batch"] = sv.get("_batch", "")
    new_sv["_campaign"] = sv.get("_campaign", "")
    new_sv["_magnet_id"] = magnet.id
    new_sv["_hook_id"] = hook_id
    new_sv["_config_version"] = config_version
    return new_sv, unfilled


def sent_magnets_for_person(attio, person_id: str) -> frozenset[str]:
    """Every magnet id already sent to this person, across all 4 magnet
    campaigns (CONTEXT.md §3.14 "Dispatch per-lead path": "`out[pid]
    ['magnets']` = the set of `enrollment_magnet(row)`" for enrollment
    rows whose outcome isn't `Never sent`). The same `_history` rule
    dispatch's own per-lead gate uses, never scoped to one campaign."""
    from .attio import Attio
    from . import sales_send
    rows = attio.query("campaign_enrollments", {"person": {"target_record_id": person_id}}, limit=50)
    out = set()
    for row in rows:
        if Attio.value(row, "outcome") == account_state.NEVER_SENT_OUTCOME:
            continue
        m = sales_send.enrollment_magnet(row)
        if m:
            out.add(m)
    return frozenset(out)


def _load_outreach_copy_config():
    """Lazy `outreach_copy.load()` (W1's module; the exported YAML on
    disk). A missing module or an unreadable config must never crash
    `set-magnet` with a traceback: it refuses the magnet as unknown
    instead (the same observable refusal a genuinely unknown id gets),
    since either way there is no config to check the id against."""
    try:
        from . import outreach_copy
        return outreach_copy.load()
    except Exception:
        return None


def _thread_state_key(email: str) -> str:
    """The exact key `reply_agent.ReplyAgent.thread_key` builds
    (`<prefix>reply-threads/<urlquoted lowercase email>.json`). set-magnet
    has no `--env` (its frozen CLI is prod-only, same as its own
    `_campaign_ids("prod")`/`_provider("prod", ...)` calls), so the prefix
    is the literal `"prod/"` `reply_agent`'s OWN CLI sets for `--env prod`
    (`cfg.prefix = "prod/" if args.env == "prod" else "dev/"`) -- never
    `REPLY_STATE_PREFIX`, which is a Lambda-only env var deploy.sh sets
    and a bare local run never exports (the gap that made every lookup
    here silently read the wrong, unprefixed key)."""
    return f"prod/reply-threads/{urllib.parse.quote(email.lower(), safe='')}.json"


def _update_thread_for_magnet_change(email: str, *, magnet, hook_id: str, apply: bool,
                                     hook_name: str = "") -> list[str]:
    """Best-effort: both thread-state updates CONTEXT.md §3.14 "set-magnet"
    names together (same S3 object, one read and one write): clears the
    cached `magnet_ref` (reply_agent re-derives it from the enrollment on
    next use) and, when a thread `magnet` record already exists (chase.py
    `magnet_record`: `{id, name, hook_id, hook_name, status, ...}`),
    rewrites its `id`/`name`/`hook_id`/`hook_name` to the new magnet/hook
    so chase's delivery draft and the reply agent point at what was
    actually pushed, never the one Luka asked to change away from. Never
    raises: a store failure here must never undo the send_vars/
    review_email write set-magnet already applied; it is reported and
    skipped. Returns one or two status lines (never both empty)."""
    bucket = _dev_bucket()
    key = _thread_state_key(email)
    try:
        state = _s3_get_json(bucket, key)
    except Exception as e:
        return [f"thread state: could not read ({type(e).__name__}: {e}), skipped"]
    if not state:
        return ["thread magnet_ref cache: none cached, nothing to clear",
                "thread magnet record: no thread state for this lead, nothing to update"]
    lines: list[str] = []
    new_state = dict(state)
    changed = False
    if "magnet_ref" in new_state:
        lines.append("would clear the thread's cached magnet_ref" if not apply
                    else "cleared the thread's cached magnet_ref")
        if apply:
            new_state.pop("magnet_ref", None)
            changed = True
    else:
        lines.append("thread magnet_ref cache: none cached, nothing to clear")
    rec = new_state.get("magnet")
    if isinstance(rec, dict):
        lines.append("would update the thread's magnet record to the new magnet/hook"
                    if not apply else "updated the thread's magnet record to the new magnet/hook")
        if apply:
            new_rec = dict(rec)
            new_rec["id"], new_rec["name"] = magnet.id, magnet.name
            if hook_id:
                new_rec["hook_id"] = hook_id
            if hook_name:
                new_rec["hook_name"] = hook_name
            new_state["magnet"] = new_rec
            changed = True
    else:
        lines.append("thread magnet record: none on this thread, nothing to update")
    if not apply or not changed:
        return lines
    try:
        _s3_put_json(bucket, key, new_state)
    except Exception as e:
        return lines + [f"thread state: write failed ({type(e).__name__}: {e}), skipped"]
    return lines


def _magnet_needed_entry(attio, person_id: str) -> dict | None:
    """This person's Magnet needed entry (`magnet_list.show`), or None."""
    from . import magnet_list
    return next((e for e in magnet_list.show(attio) if e.get("person_id") == person_id), None)


def _magnet_needed_sync(attio, person_id: str, values: dict) -> None:
    from . import magnet_list
    magnet_list.sync(attio, person_id=person_id, values=values)


def _set_magnet_after_dispatch(attio, *, person_id: str, email: str, cid: str, magnet,
                               hook_id: str, hook_name: str, config_version: str,
                               apply: bool) -> list[str]:
    """CONTEXT.md §3.14 "set-magnet" ("After dispatch"): updates the
    enrollment's magnet_id/hook_id, clears the thread's cached
    `magnet_ref` and updates any thread `magnet` record, updates any
    Magnet needed entry, and prints that Smartlead's email_2/email_3 still
    hold the old text (fixed with `unpush --fix`, D18 for a real
    prospect). With `apply`, every write is READ BACK; returns the list of
    problems (a failed write or a read-back that disagrees), empty when
    every write landed. Dry: prints what it would do, writes nothing."""
    from .attio import Attio
    problems: list[str] = []
    want_enr = {"magnet_id": magnet.id, "hook_id": hook_id, "config_version": config_version}
    try:
        enrollment = _find_enrollment(attio, person_id, cid)
    except Exception as e:
        enrollment = None
        problems.append(f"enrollment read failed: {type(e).__name__}: {e}")
    if enrollment is not None:
        eid = Attio.record_id(enrollment)
        print(f"  {'would update' if not apply else 'updating'} the enrollment's "
              f"magnet_id/hook_id/config_version ({eid}): "
              f"{Attio.value(enrollment, 'magnet_id')!r} -> {magnet.id!r}")
        if apply:
            try:
                from . import dispatch as _dispatch_mod
                attio.merge(_dispatch_mod.ENROLLMENTS, eid, want_enr)
                back = _find_enrollment(attio, person_id, cid)
                got = {k: str(Attio.value(back, k) or "") for k in want_enr} if back else {}
                if got != want_enr:
                    problems.append(f"enrollment {eid} read back {got}, want {want_enr}")
                else:
                    print(f"  enrollment {eid} read back: magnet_id {magnet.id!r} · "
                          f"hook_id {hook_id!r} · config_version {config_version!r}")
            except Exception as e:
                problems.append(f"enrollment update failed: {type(e).__name__}: {e}")
    elif not problems:
        print("  (no enrollment on this campaign; nothing to update there)")
    for line in _update_thread_for_magnet_change(email, magnet=magnet, hook_id=hook_id,
                                                 hook_name=hook_name, apply=apply):
        print(f"  {line}")
        if apply and ("failed" in line or "could not read" in line):
            problems.append(f"thread state: {line}")
    if apply:
        try:
            state = _s3_get_json(_dev_bucket(), _thread_state_key(email))
        except Exception as e:
            state = None
            problems.append(f"thread state read-back failed: {type(e).__name__}: {e}")
        if state:
            rec = state.get("magnet") if isinstance(state.get("magnet"), dict) else None
            if "magnet_ref" in state:
                problems.append("thread state read back still holds magnet_ref")
            elif rec is not None and (rec.get("id") != magnet.id
                                      or (hook_id and rec.get("hook_id") != hook_id)):
                problems.append(f"thread magnet record read back {rec.get('id')!r}/"
                                f"{rec.get('hook_id')!r}, want {magnet.id!r}/{hook_id!r}")
            else:
                print("  thread state read back: no magnet_ref cached"
                      + (f" · magnet record {rec.get('id')!r}" if rec is not None else ""))
    want_list = {"magnet": f"{magnet.id} · {magnet.name}",
                 "hook": f"{hook_id} · {hook_name}" if hook_name else hook_id}
    try:
        entry = _magnet_needed_entry(attio, person_id)
    except Exception as e:
        entry = None
        problems.append(f"Magnet needed read failed: {type(e).__name__}: {e}")
    if entry is not None:
        print(f"  {'would update' if not apply else 'updating'} the Magnet needed entry: "
              f"{entry.get('magnet')!r} -> {want_list['magnet']!r}")
        if apply:
            try:
                _magnet_needed_sync(attio, person_id, want_list)
                back = _magnet_needed_entry(attio, person_id) or {}
                got = {k: back.get(k) for k in want_list}
                if got != want_list:
                    problems.append(f"Magnet needed entry read back {got}, want {want_list}")
                else:
                    print(f"  Magnet needed entry read back: {want_list['magnet']!r} · "
                          f"{want_list['hook']!r}")
            except Exception as e:
                problems.append(f"Magnet needed update failed: {type(e).__name__}: {e}")
    elif not any(p.startswith("Magnet needed") for p in problems):
        print("  (no Magnet needed entry for this person; nothing to update there)")
    print("  Smartlead's email_2/email_3 still hold the OLD text for this lead "
          "(fixed with 'unpush --fix', D18 for a real prospect)")
    return problems


def _send_vars_of(person: dict) -> dict:
    from .attio import Attio
    raw = Attio.value(person, "send_vars") or "{}"
    try:
        return json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    except (TypeError, ValueError):
        return {}


#: Every send_vars key set-magnet writes or pins, checked on read-back.
_SET_MAGNET_READBACK_KEYS = ("_magnet_id", "_hook_id", "_config_version", "email_2", "email_3",
                             "subject_1", "email_1", "_batch", "_campaign")


class DispatchStateUnreadable(RuntimeError):
    """set-magnet could not tell whether the lead is already pushed."""


def _set_magnet_dispatch_state(attio, *, person_id: str, email: str,
                               campaign_name: str) -> tuple[str | None, bool]:
    """`(cid, already_dispatched)` for set-magnet. "After dispatch" = this
    person is already PUSHED into THIS campaign (send_vars `_campaign`):
    a live (not Never sent) enrollment on it, or Smartlead listing them as
    a lead of it. Never a global GET /leads/?email=: a lead in some other
    (legacy, other lane) campaign is not "pushed".

    FAILS CLOSED: every read that decides the answer either succeeds or
    raises `DispatchStateUnreadable` naming the cause. An unreadable
    Campaigns tab, a `_campaign` with no id on it, a failed enrollment
    query, no Smartlead key or a failed Smartlead lookup is never read as
    "never pushed" (that would skip every after-dispatch write while the
    reply agent keeps answering on the old magnet). Only a send_vars
    with no `_campaign` at all, which dispatch cannot push, is
    "not dispatched" without a read."""
    from .attio import Attio
    if not campaign_name:
        return None, False
    try:
        ids = _campaign_ids_strict("prod")
    except CampaignIdsUnreadable as e:
        raise DispatchStateUnreadable(f"the {CAMPAIGNS_TAB} tab could not be read ({e})") from e
    cid = ids.get(campaign_name)
    if not cid:
        raise DispatchStateUnreadable(
            f"campaign {campaign_name!r} has no smartlead_id on the {CAMPAIGNS_TAB} tab")
    try:
        enrollment = _find_enrollment(attio, person_id, cid)
    except Exception as e:
        raise DispatchStateUnreadable(
            f"the Attio enrollments could not be read ({type(e).__name__}: {e})") from e
    if (enrollment is not None
            and Attio.value(enrollment, "outcome") != account_state.NEVER_SENT_OUTCOME):
        return cid, True
    provider = _provider("prod", apply=False)
    if not getattr(provider, "api_key", None):
        raise DispatchStateUnreadable(
            f"no Smartlead API key, so Smartlead's leads in campaign {cid} cannot be read")
    try:
        return cid, _in_magnet_campaigns(provider, email, {cid})
    except Exception as e:
        raise DispatchStateUnreadable(
            f"the Smartlead lead lookup failed ({type(e).__name__}: {e})") from e


def cmd_set_magnet(args) -> int:
    attio = _attio_client(apply=args.apply)
    person = attio.by_ids("people", [args.person]).get(args.person)
    if person is None:
        print(f"REFUSED: {args.person} is not an Attio person", file=sys.stderr)
        return 2
    from .attio import Attio
    cfg = _load_outreach_copy_config()
    magnet = cfg.magnet(args.magnet) if cfg is not None else None
    try:
        already_sent = args.magnet in sent_magnets_for_person(attio, args.person)
    except Exception as e:
        print(f"REFUSED: the magnets already sent to {args.person} could not be read "
              f"({type(e).__name__}: {e}); nothing written", file=sys.stderr)
        return 2
    refusal = set_magnet_refusal(magnet_id=args.magnet, magnet_known=magnet is not None,
                                 already_sent=already_sent)
    if refusal:
        print(refusal, file=sys.stderr)
        return 2
    send_vars = _send_vars_of(person)
    person_id = Attio.record_id(person) if (person.get("id") or {}).get("record_id") else args.person
    email = Attio.value(person, "email_addresses") or ""
    try:
        cid, already_dispatched = _set_magnet_dispatch_state(
            attio, person_id=person_id, email=email, campaign_name=send_vars.get("_campaign", ""))
    except DispatchStateUnreadable as e:
        print(f"REFUSED: cannot tell whether {args.person} is already dispatched: {e}; "
              f"nothing written", file=sys.stderr)
        return 2
    review_email = Attio.value(person, "review_email") or ""
    from . import dispatch as _dispatch_mod
    first_name, _ = _dispatch_mod._names(person)
    company_name = _person_company_name(attio, person)
    from .reply_text import short_company_name
    values = {"first_name": first_name, "company": short_company_name(company_name)}
    hook_id = args.hook or send_vars.get("_hook_id", "")
    hook = cfg.hook(hook_id) if cfg is not None and hasattr(cfg, "hook") and hook_id else None
    hook_name = hook.name if hook is not None else ""
    config_version = cfg.version if cfg is not None else send_vars.get("_config_version", "")
    old_magnet_id = send_vars.get("_magnet_id", "")
    old_hook_status = Attio.value(person, "hook_status")
    new_send_vars, unfilled = rewrite_send_vars_for_magnet(
        send_vars, magnet=magnet, hook_id=hook_id, config_version=config_version, values=values)
    new_review_email = rewrite_pair_line(review_email, set_magnet_pair_label(cfg, hook_id, magnet))
    print(f"{'would rewrite' if not args.apply else 'rewriting'} {args.person}: "
          f"magnet {old_magnet_id!r} -> {magnet.id!r}")
    for key in ("_magnet_id", "_hook_id", "_config_version", "email_2", "email_3"):
        print(f"  {key}: {send_vars.get(key, '')!r} -> {new_send_vars.get(key, '')!r}")
    print(f"  Pair: {pair_line_of(review_email)!r} -> {pair_line_of(new_review_email)!r}")
    print(f"  hook_status: {old_hook_status!r} (unchanged)")
    if unfilled:
        print(f"  unfilled tokens left in email_2/email_3: {unfilled}", file=sys.stderr)
    if not args.apply:
        if already_dispatched:
            _set_magnet_after_dispatch(attio, person_id=person_id, email=email, cid=cid,
                                       magnet=magnet, hook_id=hook_id, hook_name=hook_name,
                                       config_version=config_version, apply=False)
        return 0
    if unfilled:
        # A prospect could otherwise get literal {{ }} braces (render
        # treats the identical case as review:missing_variable, a stop).
        print(f"REFUSED: unfilled tokens left in email_2/email_3: {unfilled}; fix the magnet's "
              f"templates or the person's values before --apply", file=sys.stderr)
        return 2
    problems: list[str] = []
    try:
        attio.merge(_dispatch_mod.PEOPLE, person_id,
                    {"send_vars": json.dumps(new_send_vars), "review_email": new_review_email})
    except Exception as e:
        print(f"FAILED: the person write did not land ({type(e).__name__}: {e}); nothing else "
              f"was changed", file=sys.stderr)
        return 1
    refreshed = attio.by_ids("people", [person_id]).get(person_id) or {}
    refreshed_sv = _send_vars_of(refreshed)
    for key in _SET_MAGNET_READBACK_KEYS:
        if str(refreshed_sv.get(key, "")) != str(new_send_vars.get(key, "")):
            problems.append(f"send_vars {key} read back {refreshed_sv.get(key, '')!r}, want "
                            f"{new_send_vars.get(key, '')!r}")
    if (Attio.value(refreshed, "review_email") or "") != new_review_email:
        problems.append(f"review_email read back Pair "
                        f"{pair_line_of(Attio.value(refreshed, 'review_email'))!r}, want "
                        f"{pair_line_of(new_review_email)!r}")
    print(f"{args.person} · read back: _magnet_id {refreshed_sv.get('_magnet_id', '')!r} · "
          f"_hook_id {refreshed_sv.get('_hook_id', '')!r} · "
          f"_config_version {refreshed_sv.get('_config_version', '')!r} · "
          f"Pair {pair_line_of(Attio.value(refreshed, 'review_email'))!r}")
    if already_dispatched and not problems:
        problems += _set_magnet_after_dispatch(
            attio, person_id=person_id, email=email, cid=cid, magnet=magnet, hook_id=hook_id,
            hook_name=hook_name, config_version=config_version, apply=True)
    for problem in problems:
        print(f"FAILED: {problem}", file=sys.stderr)
    return 1 if problems else 0


# ---------------------------------------------------------------------- activate

def activate_guard(*, name: str, campaign_id: str, campaign_exists: bool, is_magnet_name: bool,
                   lead_count: int, readback_all_equal_by_batch: dict[str, bool],
                   has_approved_magnet_dispatch: bool) -> tuple[bool, str]:
    """PURE: every refusal CONTEXT.md §3.14 "activate" names, in order.
    `(ok, message)`; `ok=True` with a `"skipped"` message is the 0-lead
    case, which is not a refusal (exit 0, nothing started), checked
    BEFORE the after-approval proof (a campaign nobody has leads for yet
    is skipped outright, never refused for lacking a dispatch it could
    never have received). The unknown-id message is byte for byte
    `REFUSED: campaign <id> not found` (the live negative test:
    `--campaign-id 999999999` -> `REFUSED: campaign 999999999 not
    found`); the skip message is byte for byte `skipped <name>: 0 leads
    (Smartlead refuses an empty start)` (the name is already in the
    message; the caller prints it as-is, never prefixed again).
    `has_approved_magnet_dispatch` is computed once, across all 4 magnet
    campaign ids together (CONTEXT.md §3.14: "one applied non-e2e report
    with a send into ANY of the 4 magnet ids"), never scoped to just this
    one campaign's own id."""
    if not campaign_exists:
        return False, f"REFUSED: campaign {campaign_id} not found"
    if not is_magnet_name:
        return False, "REFUSED: not one of the 4 magnet campaign names"
    if not readback_all_equal_by_batch:
        return False, "REFUSED: no batch named; pass --batch"
    not_equal = [b for b, ok in readback_all_equal_by_batch.items() if not ok]
    if not_equal:
        return False, f"REFUSED: READBACK not all equal for batch(es) {', '.join(sorted(not_equal))}"
    if lead_count == 0:
        return True, f"skipped {name}: 0 leads (Smartlead refuses an empty start)"
    if not has_approved_magnet_dispatch:
        return False, ("REFUSED: no applied dispatch report (non-e2e batch) has sent into a "
                       "magnet campaign yet. Activate only after Luka's first approved magnet dispatch")
    return True, "ok"


def _has_approved_magnet_dispatch(magnet_ids: set[str], *, created_at: dict[str, str],
                                  runs_dir: str | None = None) -> bool:
    """Scans every applied dispatch report in `runs/` (never an `e2e-`
    batch) for a `per_lead.sends` entry whose `campaign_id` is ANY of
    `magnet_ids` (CONTEXT.md §3.14: "a send into any of the 4 magnet
    ids", never scoped to one campaign's own id) and whose report started
    after THAT campaign's `created_at`. A directory scan, not
    `report.all`: that API answers for one named batch, and this proof
    must look across every batch. `runs_dir` is injected by `--selftest`,
    which never reads the real `runs/` directory for this."""
    runs_dir = runs_dir or _runs_dir()
    for path in sorted(glob.glob(os.path.join(runs_dir, "*-dispatch*.json"))):
        base = os.path.basename(path)
        if "-dry" in base:
            continue
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        if doc.get("applied") is not True:
            continue
        # Every reader reads `d['report'][...]`, never the top level
        # (CONTEXT.md §3.14 "Persisted fields"): dispatch.py's finalize
        # step writes `batch` into the nested `extra`/`report` dict
        # (`rep.get("batch")` -> `report['report']['batch']`), never at
        # the document's top level. A top-level `doc.get("batch")` is
        # always "" on a real report, so the e2e- exclusion just below
        # would silently never fire.
        batch = ((doc.get("report") or {}).get("batch")) or ""
        if batch.startswith("e2e-"):
            continue
        started = doc.get("started") or ""
        for send in (((doc.get("report") or {}).get("per_lead") or {}).get("sends") or []):
            cid = str(send.get("campaign_id") or "")
            if cid in magnet_ids and started > created_at.get(cid, ""):
                return True
    return False


def _campaign_or_not_found(provider, cid):
    """`provider.campaign(cid)`, but a live not-found response never
    crashes this module: caught as a REFUSAL (c = None) the same as a
    locally-unknown id, same as `SmartleadProvider.campaign()`'s own
    `_get_404_none` already does for its first read. F14.4 live negative
    (DS4 step 5): `activate --campaign-id 999999999 --apply` raised
    `SmartleadError` straight out of `provider.campaign(...)` (Smartlead's
    `{"error":"Campaign not found - Invalid campaign_id."}`, 404) — the
    404 landed on a LATER read inside `campaign()` (sequences or
    email-accounts), which `_get_404_none` never sees, so this module's
    own call sites can't lean on that method alone. Only a 404 / not-found
    `SmartleadError` resolves to `None` here; anything else (auth, a 5xx
    after retries, a network error) still raises — never swallowed."""
    try:
        return provider.campaign(cid)
    except SmartleadError as e:
        msg = str(e)
        if "-> 404" in msg or "not found" in msg.lower():
            return None
        raise


def cmd_activate(args) -> int:
    if args.env != "prod":
        return _activate_dev(args)
    provider = _provider("prod", apply=args.apply)
    ids_by_name = _campaign_ids("prod")
    campaign_id_override = getattr(args, "campaign_id", None)
    if campaign_id_override:
        # The live negative test (CONTEXT.md §3.14 "activate"): a direct
        # `--campaign-id` target, resolved before any batch or READBACK
        # work, and before building any status call. An id this module
        # doesn't recognise as one of the 4 prod names is never silently
        # activated, whether or not Smartlead has heard of it.
        name_by_id = {v: k for k, v in ids_by_name.items()}
        name = name_by_id.get(campaign_id_override)
        c = _campaign_or_not_found(provider, campaign_id_override)
        ok, msg = activate_guard(
            name=name or str(campaign_id_override), campaign_id=campaign_id_override,
            campaign_exists=c is not None, is_magnet_name=name in PROD_CAMPAIGN_NAMES,
            lead_count=1, readback_all_equal_by_batch={"-": True}, has_approved_magnet_dispatch=True)
        if not ok:
            print(msg, file=sys.stderr)
            return 2
        target_names = [name]
    else:
        target_names = list(PROD_CAMPAIGN_NAMES)
    readback_cache: dict[str, bool] = {}
    for batch in args.batch:
        rc = cmd_readback(argparse.Namespace(email=None, batch=batch, env="prod"))
        readback_cache[batch] = (rc == 0)
    # Resolve every target's id, campaign and lead count FIRST, so the
    # after-approval proof below can be computed once, across all 4 magnet
    # ids together, never scoped to one campaign's own id alone (CONTEXT.md
    # §3.14: "one applied non-e2e report with a send into any of the 4
    # magnet ids").
    campaigns: dict[str, object] = {}
    lead_counts: dict[str, int] = {}
    created_at: dict[str, str] = {}
    for name in target_names:
        cid = ids_by_name.get(name)
        c = _campaign_or_not_found(provider, cid) if cid else None
        campaigns[name] = c
        lead_counts[name] = _lead_count(provider, c)
        if c is not None and cid:
            created_at[cid] = (c.raw or {}).get("created_at", "")
        print(f"{name}: lead_count {lead_counts[name]}")
    magnet_ids = {ids_by_name[n] for n in target_names if n in ids_by_name}
    has_proof = _has_approved_magnet_dispatch(magnet_ids, created_at=created_at)
    exit_code = 0
    for name in target_names:
        cid = ids_by_name.get(name)
        c = campaigns[name]
        ok, msg = activate_guard(
            name=name, campaign_id=cid or "", campaign_exists=c is not None,
            is_magnet_name=True, lead_count=lead_counts[name],
            readback_all_equal_by_batch=readback_cache, has_approved_magnet_dispatch=has_proof)
        if not ok:
            print(f"{name}: {msg}", file=sys.stderr)
            exit_code = 2
            continue
        if msg.startswith("skipped"):
            print(msg)
            continue
        if c is not None and c.status == "active":
            print(f"{name}: already active")
            continue
        print(f"{'would activate' if not args.apply else 'activating'} {name} ({cid})")
        if args.apply:
            provider.activate(cid)
    return exit_code


def _activate_dev(args) -> int:
    """In dev it starts only `dev-e2e/` names (CONTEXT.md §3.14 "activate").
    `unpush-check` never activates, whatever command is run: CONTEXT.md
    §3.11 names it as the one campaign that stays DRAFTED on purpose, so
    `unpush` can be exercised against a lead that was never started."""
    for name in DEV_CAMPAIGN_NAMES:
        if not name.startswith("dev-e2e/"):
            print(f"REFUSED: {name} is not a dev-e2e/ name", file=sys.stderr)
            return 2
    ids_by_name = _campaign_ids("dev")
    provider = _provider("dev", apply=args.apply)
    for name in DEV_CAMPAIGN_NAMES:
        if name == DEV_UNPUSH_CHECK_CAMPAIGN:
            print(f"{name}: never activated (CONTEXT.md §3.11)")
            continue
        cid = ids_by_name.get(name)
        if cid is None:
            print(f"{name}: no id on record yet (export SALES_DEV_CAMPAIGNS_JSON first)")
            continue
        c = provider.campaign(cid)
        if c is not None and c.status == "active":
            print(f"{name}: already active")
            continue
        print(f"{'would activate' if not args.apply else 'activating'} {name} ({cid})")
        if args.apply:
            provider.activate(cid)
    return 0


def _lead_count(provider, c) -> int:
    """How many leads the campaign holds. LIVE BUG #3 (2026-10-28, PROBE-0):
    `GET /campaigns/{id}` carries no `lead_count` key at all on Smartlead's
    real response — confirmed live on 4253751/4253753, both holding real
    leads (READBACK, `GET /campaigns/{id}/leads` and the analytics
    `campaign_lead_stats` all agreed on 3 and 5) while the old
    `c.raw.get('lead_count')` read nothing and this printed 0 for every
    campaign. The real count comes from the campaign's OWN leads listing
    instead: one cheap `GET /campaigns/{id}/leads?offset=0&limit=1`, read
    as `total_leads` (the same key `_add_lead_ok` trusts off `add_lead`'s
    response) — through the provider's own `_request`, so its
    retry/backoff/error handling applies, never a bare call.

    FAILS CLOSED: `c is None`, a raised `SmartleadError`, a non-dict
    response or a missing/non-numeric `total_leads` all read as 0 — the
    same number a genuinely empty campaign reads — so an unreadable count
    can only ever cause the 0-lead SKIP (`activate_guard`'s
    "Smartlead refuses an empty start" line), never a wrongful activation.

    Takes the already-resolved `Campaign | None` for the CAMPAIGN itself
    (never re-fetches it): the caller in `cmd_activate` already ran
    `provider.campaign(cid)` through `_campaign_or_not_found` once; a
    second raw call there would hit the exact same live not-found error a
    second time, uncaught (F14.4). The leads-listing call here is a
    different, narrowly-scoped endpoint, not a repeat of that one."""
    if c is None:
        return 0
    try:
        resp = provider._request(
            "GET", f"/campaigns/{c.id}/leads", params={"offset": 0, "limit": 1})
    except SmartleadError:
        return 0
    if not isinstance(resp, dict):
        return 0
    try:
        return max(0, int(resp.get("total_leads") or 0))
    except (TypeError, ValueError):
        return 0


# ------------------------------------------------------------------- resolvers

class CampaignIdsUnreadable(RuntimeError):
    """The campaign ids could not be read at all (a failed `gsheets get`,
    expired auth, a box without the helper, a tab with no `name`/
    `smartlead_id` header, an unparseable dev JSON). Distinct from "read
    fine, this name has no id", which is just an absent key."""


def _campaign_ids_strict(env: str) -> dict[str, str]:
    """`{name: smartlead_id}` for every name this module cares about, in
    `env`; RAISES `CampaignIdsUnreadable` (naming the cause) when the
    source cannot be read. The 4 prod names (and the 5 legacy ones) live
    on the planner Campaigns tab's own id column; the dev names never do
    (CONTEXT.md §3.11/§3.14: "their ids are printed as
    SALES_DEV_CAMPAIGNS_JSON"), so `env == "dev"` reads that JSON object
    straight off the environment instead, the same env var `cmd_campaigns
    --env dev --apply` prints for the operator to export (never exported
    = no ids yet, `{}`, not an error). Any path whose one-way write
    depends on "is this lead already dispatched?" (set-magnet) calls this
    one, so an unreadable tab refuses instead of reading as "never
    pushed"."""
    if env == "dev":
        raw = os.environ.get("SALES_DEV_CAMPAIGNS_JSON", "")
        if not raw.strip():
            return {}
        try:
            ids = json.loads(raw)
        except json.JSONDecodeError as e:
            raise CampaignIdsUnreadable(f"SALES_DEV_CAMPAIGNS_JSON is not JSON ({e})") from e
        return {str(k): str(v) for k, v in (ids or {}).items() if k and v}
    try:
        client = _sheet_client(argparse.Namespace(apply=False))
        grid = client.get(f"'{CAMPAIGNS_TAB}'!A1:Z300")
    except Exception as e:
        raise CampaignIdsUnreadable(f"{type(e).__name__}: {e}") from e
    if not grid:
        raise CampaignIdsUnreadable(f"the {CAMPAIGNS_TAB} tab read back empty")
    idx = header_index(grid[0])
    if "name" not in idx or "smartlead_id" not in idx:
        raise CampaignIdsUnreadable(f"the {CAMPAIGNS_TAB} tab has no name/smartlead_id header")
    out = {}
    for row in grid[1:]:
        name = _cell(row, idx, "name").strip()
        cid = _cell(row, idx, "smartlead_id").strip()
        if name and cid:
            out[name] = cid
    return out


def _campaign_ids(env: str) -> dict[str, str]:
    """`_campaign_ids_strict`, but an unreadable source is `{}`, never a
    crash: for readers that already fail closed on missing ids
    themselves (READBACK's "magnet campaign ids unreadable", activate's
    `REFUSED: campaign <id> not found`). Never for a path that decides
    whether a lead was already dispatched (set-magnet uses the strict
    one)."""
    try:
        return _campaign_ids_strict(env)
    except CampaignIdsUnreadable:
        return {}


def _sheet_client(args):
    """Lazy `tools.planner.sheet.GsheetsCLI`. Never imported at module
    level (Lambda-safety rule, module docstring)."""
    from tools.planner.sheet import DEFAULT_SHEET_ID, GsheetsCLI
    return GsheetsCLI(sheet_id=SHEET_ID, dry_run=not getattr(args, "apply", False))


def _attio_client(*, apply: bool):
    from .attio import Attio
    return Attio(dry_run=not apply)


def _provider(env: str, *, apply: bool) -> SmartleadProvider:
    return SmartleadProvider(dry_run=not apply)


# -------------------------------------------------------------------- canary

def canary_guard(*, has_approved_magnet_dispatch: bool, donor_found: bool, address_is_e2e: bool,
                 push_count: int, other_pushes: int = 0) -> tuple[bool, str]:
    """PURE: every refusal CONTEXT.md §3.14 "canary" names, in order
    (F22.7). `(ok, message)`. `push_count` is the dry dispatch's own
    reported push count; "a routing that would push 2 is refused"
    generalises to "refused whenever it is not exactly 1", the same way
    an unparseable dry-run output (`-1`, `canary_dispatch_check`'s own
    failure sentinel) is refused rather than silently passed."""
    if not has_approved_magnet_dispatch:
        return False, ("REFUSED: no applied dispatch report (non-e2e batch) has sent into a "
                       "magnet campaign yet; canary needs Luka's first approved magnet dispatch")
    if not donor_found:
        return False, ("REFUSED: no donor row found (checked the stage batch's own verified "
                       "file first, then the newest exerciser verified file)")
    if push_count != 1:
        return False, f"REFUSED: the dry dispatch would push {push_count}, not exactly 1"
    if other_pushes != 0:
        return False, (f"REFUSED: the dry dispatch would push {other_pushes} other lead(s); "
                       f"a canary routing pushes only the canary")
    if not address_is_e2e:
        return False, "REFUSED: the canary address is not an e2e seed"
    return True, "ok"


def _pair_magnet(pair: str) -> str:
    return (pair or "").split("x")[-1] if "x" in (pair or "") else ""


def select_canary_donor(stage_verified_rows: list[dict], exerciser_verified_rows: list[dict], *,
                        magnet_id: str, level: str, hook_id: str = "") -> dict | None:
    """PURE: CONTEXT.md §3.14 "canary": "donor = a verified row from the
    stage batch's own verified file first, then the newest exerciser
    verified file, same pair (same level where possible)." Each row:
    `{record_id, pair: 'H1x90', level: 'L2', ...}`. The frozen CLI
    (`canary --stage s2 --magnet <id> --level <L> [--apply]`) carries no
    `--hook`, so `hook_id` defaults to `""` and donor selection then
    matches on `magnet_id` alone (any hook): same level first, then any
    level. When a caller DOES pass `hook_id` (an optional extra this
    module also accepts), an exact `(pair, level)` or `pair` match is
    tried FIRST, ahead of the magnet-only passes, same stage-then-
    exerciser order. Tries the stage rows for an exact (pair, level)
    match, then the stage rows for just the pair (any level), then the
    same two passes against the exerciser rows; `None` when nothing
    matches anywhere (F22.7: "no
    donor refuses")."""
    pair = f"{hook_id}x{magnet_id}" if hook_id else ""
    for rows in (stage_verified_rows or [], exerciser_verified_rows or []):
        if pair:
            same_level = [r for r in rows if r.get("pair") == pair and r.get("level") == level]
            if same_level:
                return same_level[0]
            same_pair = [r for r in rows if r.get("pair") == pair]
            if same_pair:
                return same_pair[0]
        same_level_magnet = [r for r in rows
                             if _pair_magnet(r.get("pair", "")) == magnet_id and r.get("level") == level]
        if same_level_magnet:
            return same_level_magnet[0]
        same_magnet = [r for r in rows if _pair_magnet(r.get("pair", "")) == magnet_id]
        if same_magnet:
            return same_magnet[0]
    return None


def canary_seed_address(stage: str, *, level: str = "", magnet_id: str = "") -> str:
    """The canary's own seed address (CONTEXT.md §3.14 "Canaries,
    exerciser, P": label `e2e-s<k>-canary`, `+e2e-` seed shape). Matches
    `canary.E2E_ADDRESS_RE` by construction. `level`/`magnet_id`, when
    given, are folded into the slug so several canaries run in the same
    stage (one per level, or a retry on a different magnet) each get
    their OWN person rather than the one fixed address every call used
    to share (CONTEXT.md §3.14: "a new person per stage, never
    reused")."""
    k = stage[-1] if stage and stage[-1:].isdigit() else "2"
    bits = "-".join(x for x in (str(level or "").lower(), str(magnet_id or "")) if x)
    slug = f"s{k}-canary-{bits}" if bits else f"s{k}-canary"
    return f"lukaeric+e2e-{slug}@naironapp.com"


def _campaign_name_for_level(level: str) -> str:
    idx = {"L4": 0, "L3": 1, "L2": 2, "L1": 3}.get(level)
    return PROD_CAMPAIGN_NAMES[idx] if idx is not None else ""


def _level_of_campaign_name(name: str | None) -> str:
    """The level (`L4`..`L1`) whose prod magnet campaign is `name`, else
    `""`. The inverse of `_campaign_name_for_level`."""
    name = (name or "").strip()
    return next((lv for lv in LEVELS_IN_ORDER if _campaign_name_for_level(lv) == name), "")


#: The segment key the canary's own Attio facts give under
# `segment.key_and_facts`: the company `_ensure_canary_company` writes
# (niche Property Management, no sub-niche, 11-50) and a person
# `_create_canary_person` writes with no seniority, role_type or
# outreach_track. Only used when the live records cannot be read; dispatch
# still routes a person pinned by `person_campaign` whose live key differs,
# re-keyed onto the segment carrying the pinned campaign
# (`route:segment_rekeyed`, dispatch.py 2026-10-06).
CANARY_SEGMENT_KEY_FALLBACK = ("Property Management / no-sub / 11-50 / no-seniority / "
                               "no-role / no-track")


def _canary_segment_key(attio, record_id: str) -> str:
    """The canary's routing segment key exactly as dispatch computes it:
    `segment.key_and_facts` on the person and their company, both read by
    id the way `Dispatcher._load_queued` reads them. Read-only.
    `CANARY_SEGMENT_KEY_FALLBACK` when either read fails."""
    try:
        from .segment import key_and_facts
        person = (attio.by_ids("people", [record_id]) or {}).get(record_id)
        if person is None:
            return CANARY_SEGMENT_KEY_FALLBACK
        ref = (person.get("values") or {}).get("company") or []
        company_id = ref[0].get("target_record_id") if ref else None
        company = (attio.by_ids("companies", [company_id]) or {}).get(company_id) if company_id else None
        return key_and_facts(person, company)[0] or CANARY_SEGMENT_KEY_FALLBACK
    except Exception:
        return CANARY_SEGMENT_KEY_FALLBACK


def canary_routing_doc(*, record_id: str, campaign_id: str, segment_key: str) -> dict:
    """PURE: the routing `dispatch execute` needs to push ONE per-lead
    sales person, in the real `<date>-<batch>-final-routing.json` shape the
    planner writes for a sales batch (`tools.planner.route`; e.g.
    2026-10-06-sm-s2-b1-final-routing.json): the person's segment key
    mapping to `{campaigns: [cid], require, require_by_campaign: {cid:
    require}}` with `require` the sorted per-lead tokens (`email_1`,
    `email_2`, `email_3`, `subject_1`), plus the reserved keys
    `exercise_plan_routing_doc` already builds for one pick (`people`,
    `person_campaign`, `channels`/`person_channel` all Email, empty
    `person_vars`/`person_vars_expire`).

    DS7 (2026-10-28): the canary used to pass `{"people": [rid]}` alone.
    Dispatch routes by segment entry, so with none it judged no campaign
    (preflight `campaigns: {}`, `route:campaign_failed_preflight`), never
    printed a `PER-LEAD` line, and the canary refused 'could not parse'.
    Raises `ValueError` rather than ever returning that people-only shape:
    a blank record id, campaign id or segment key, or a segment key that is
    not dispatch's six-part form (it could collide with a reserved key)."""
    if not (record_id and campaign_id and segment_key):
        raise ValueError(f"canary routing needs a record id, a campaign id and a segment key "
                         f"(got {record_id!r}, {campaign_id!r}, {segment_key!r})")
    if segment_key.count(" / ") != 5:
        raise ValueError(f"not a dispatch segment key (six ' / '-joined parts): {segment_key!r}")
    require = sorted(REQUIRED_VARS)
    out: dict = {segment_key: {"campaigns": [campaign_id], "require": list(require),
                               "require_by_campaign": {campaign_id: list(require)}}}
    out.update(exercise_plan_routing_doc([{"record_id": record_id,
                                           "campaign_ids": [campaign_id]}]))
    return out


def canary_routing_problems(routing: dict, *, record_id: str, campaign_id: str) -> list[str]:
    """What dispatch would do with `routing`, judged by dispatch's OWN
    routing parsers (`normalize_routing`, `routing_people`,
    `routing_person_campaigns`, `routing_channels`,
    `routing_person_channels`, `routing_person_vars(_expire)`,
    `narrow_to_person`), never a re-implementation. `[]` = dispatch offers
    exactly this one person exactly `campaign_id`, on Email, under the
    per-lead require set; otherwise one line per broken part of the
    contract. `cmd_canary` refuses on any line before dispatch runs."""
    from . import dispatch as _d
    problems: list[str] = []
    plan = _d.normalize_routing(routing)
    carrying = {k: e for k, e in plan.items() if campaign_id in e["campaigns"]}
    if not carrying:
        problems.append(f"no segment entry routes campaign {campaign_id} (dispatch would route "
                        f"nothing: 'no campaigns routed')")
    others = sorted({c for e in plan.values() for c in e["campaigns"]} - {campaign_id})
    if others:
        problems.append(f"segment entries also route {others}")
    want = sorted(REQUIRED_VARS)
    for key, entry in carrying.items():
        got = (entry.get("require_by_campaign") or {}).get(campaign_id, entry["require"])
        if sorted(got) != want:
            problems.append(f"segment {key!r} requires {sorted(got)} for {campaign_id}, not {want}")
    people = _d.routing_people(routing)
    if people != {record_id}:
        problems.append(f"people is {sorted(people) if people is not None else None}, "
                        f"not [{record_id}]")
    person_campaigns = _d.routing_person_campaigns(routing)
    if person_campaigns != {record_id: campaign_id}:
        problems.append(f"person_campaign is {person_campaigns}, not {{{record_id}: {campaign_id}}}")
    if _d.routing_channels(routing) != {campaign_id: "Email"}:
        problems.append(f"channels is {_d.routing_channels(routing)}, not {{{campaign_id}: Email}}")
    if _d.routing_person_channels(routing) != {record_id: "Email"}:
        problems.append(f"person_channel is {_d.routing_person_channels(routing)}, "
                        f"not {{{record_id}: Email}}")
    if _d.routing_person_vars(routing) or _d.routing_person_vars_expire(routing):
        problems.append("person_vars/person_vars_expire are not empty (the copy comes from "
                        "the person's approved send_vars, never routing vars)")
    for key, entry in carrying.items():
        offered = _d.narrow_to_person(entry["campaigns"], record_id, person_campaigns)
        if offered != [campaign_id]:
            problems.append(f"dispatch would offer {record_id} {offered} under {key!r}, "
                            f"not [{campaign_id}]")
    return problems


def canary_campaign_refusal(*, level: str, campaign_id: str, donor: dict | None) -> str | None:
    """PURE: the canary's campaign is the prod magnet campaign for
    `--level` (its id off the Campaigns tab, `_campaign_ids('prod')`), and
    the donor row must have been verified for that same campaign: the
    render writes send_vars `_campaign` = the donor's campaign, and
    dispatch sends only send_vars written for the campaign it routes to
    (`send_vars_for`), so a donor from another level's campaign would be
    held `push:review_pending` after the person exists. `None` = ok."""
    name = _campaign_name_for_level(level)
    if not name:
        return f"REFUSED: unknown --level {level!r} (one of {', '.join(LEVELS_IN_ORDER)})"
    if not campaign_id:
        return (f"REFUSED: no Smartlead id for {name} on the {CAMPAIGNS_TAB} tab; nothing "
                f"created")
    donor_cid = str((donor or {}).get("campaign_id") or "")
    if donor_cid != campaign_id:
        return (f"REFUSED: donor {(donor or {}).get('record_id')} was verified for campaign "
                f"{donor_cid or '(none)'} ({(donor or {}).get('campaign_name') or '?'}), not the "
                f"--level {level} campaign {campaign_id} ({name}); the render and the dispatch "
                f"must name the same campaign. Nothing created")
    return None


def _canary_verified_glob(pattern: str) -> list[str]:
    """Best-effort: every path under `tools/research/runs/` matching
    `pattern` (a glob), oldest to newest. Research's own naming for a
    "verified" file isn't frozen at the single-path level CONTEXT.md
    §3.14 could pin a literal to without guessing a shape W3's module
    may not actually produce, so this stays a glob; `[]`, never a
    crash, when nothing matches (the donor lookup then simply finds
    nothing and `canary_guard` refuses with 'no donor row found')."""
    return sorted(glob.glob(os.path.join(_research_runs_dir(), pattern)))


def _load_verified_rows(path: str | None) -> list[dict]:
    """`[]` for `path=None` or any read/parse failure; else the rows this
    file actually holds. The real `email1-verified.json` shape (CONTEXT.md
    §3.8) is `{"run_id", "batch", "config_version", "people": {<rid>:
    {campaign_id, campaign_name, subject_1, email_1, email_2_template,
    email_3_template, values, hook_id, magnet_id, config_version,
    pair_label, verifier_note, ...}}}` -- a dict keyed by record id, no
    `pair` field of its own. Each person's dict is copied out with
    `record_id` set from its key and `pair` derived as `f'{hook_id}x
    {magnet_id}'` (`select_canary_donor` matches on `pair`). The older
    `rows`/`verified`/`picks` list shapes (this function's first, pre-W3
    guess at the format) are still accepted so nothing already built
    against them breaks; a bare list is accepted as-is."""
    if not path:
        return []
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(doc, list):
        return doc
    if isinstance(doc, dict):
        people = doc.get("people")
        if isinstance(people, dict):
            out = []
            for rid, fields in people.items():
                if not isinstance(fields, dict):
                    continue
                row = dict(fields)
                row.setdefault("record_id", rid)
                row.setdefault("pair", f"{row.get('hook_id', '')}x{row.get('magnet_id', '')}")
                # The real rows carry no `level` (live sm-s2-b1, 2026-10-28):
                # without it "same level where possible" never matched and
                # a canary took the first same-pair row at ANY level, whose
                # campaign then differs from the --level campaign.
                if not row.get("level"):
                    row["level"] = _level_of_campaign_name(row.get("campaign_name"))
                out.append(row)
            return out
        for key in ("rows", "verified", "picks"):
            if isinstance(doc.get(key), list):
                return doc[key]
    return []


def _stage_verified_rows(stage: str) -> list[dict]:
    paths = _canary_verified_glob(f"*-{stage}-*verified*.json")
    return _load_verified_rows(paths[-1]) if paths else []


def _exerciser_verified_rows(stage: str) -> list[dict]:
    paths = _canary_verified_glob("*e2e-*-x*verified*.json")
    return _load_verified_rows(paths[-1]) if paths else []


def parse_dispatch_report(out: str) -> dict | None:
    """PURE: the run report `dispatch execute` prints (`json.dumps(report,
    indent=1)`: a line that is exactly `{`, after the `  [..]` progress
    lines), or None when the output holds no such JSON object."""
    for m in re.finditer(r"(?m)^\{$", out or ""):
        try:
            doc, _ = json.JSONDecoder().raw_decode(out, m.start())
        except ValueError:
            continue
        if isinstance(doc, dict):
            return doc
    return None


def canary_dispatch_check(out: str, *, returncode: int, apply: bool, seed: str) -> dict:
    """PURE: what dispatch ACTUALLY printed, for the canary gates (F22.7).
    Parses the run report dispatch printed and its `PER-LEAD <n> would
    push|pushed` line; never assumes a value the output does not show.
    Returns `{ok, msg, per_lead, other, addr_ok, campaign_id, campaign}`:
    `per_lead` = the report's `per_lead.sends` count (-1 when nothing
    parses), `other` = every other push the run routed (`routed` counts
    every `_enroll_and_push`, per-lead ones included), `addr_ok` = at least
    one send and every send is the canary's own e2e seed. `ok` is False on
    a non-zero exit, any `!!!` line, an unparseable report, a summary line
    that disagrees with the report, or a read-back pause of the canary."""
    res = {"ok": False, "msg": "", "per_lead": -1, "other": -1, "addr_ok": False,
           "campaign_id": "", "campaign": ""}
    rep = parse_dispatch_report(out)
    verb = "pushed" if apply else "would push"
    m = re.search(rf"^PER-LEAD (\d+) {verb} ·", out or "", re.M)
    if rep is None or m is None:
        res["msg"] = f"could not parse dispatch's report and 'PER-LEAD <n> {verb}' line"
        return res
    pl = rep.get("per_lead") or {}
    sends = pl.get("sends") or []
    res["per_lead"] = len(sends)
    res["other"] = max(int(rep.get("routed") or 0) - len(sends), 0)
    emails = [str(s.get("email") or "").strip().lower() for s in sends]
    res["addr_ok"] = bool(emails) and all(canary.is_e2e(e) and e == seed.lower() for e in emails)
    if sends:
        res["campaign_id"] = str(sends[0].get("campaign_id") or "")
        res["campaign"] = str(sends[0].get("campaign") or "")
    bangs = [ln for ln in (out or "").splitlines() if ln.startswith("!!!")]
    if returncode != 0:
        res["msg"] = f"dispatch exited {returncode}"
    elif bangs:
        res["msg"] = f"dispatch printed {bangs[0]}"
    elif int(m.group(1)) != len(sends):
        res["msg"] = (f"dispatch's 'PER-LEAD {m.group(1)} {verb}' disagrees with its report "
                      f"({len(sends)} send(s))")
    elif pl.get("paused") or pl.get("pause_failed"):
        res["msg"] = f"the per-push read-back paused the canary: {pl.get('paused') or pl.get('pause_failed')}"
    else:
        res["ok"] = True
    return res


#: `_run_dispatch`'s subprocess timeouts (DS7 bug #2, 2026-10-28). A live
# prod dispatch of ONE canary measured ~120s by hand (`exit=0 secs=120`,
# printing `PER-LEAD 1 would push`): the CRM/queue load alone takes that
# long. The old 60s dry / 120s apply timeouts left no margin, so a real
# canary run routinely hit `TimeoutExpired`, which `_run_dispatch` could
# only report as `(-1, "(dispatch could not run: ...)")` and
# `canary_dispatch_check` then surfaced as the misleading "could not
# parse". Raised well past that 120s measurement for headroom. `cmd_canary`
# (dry then --apply) is the only caller today, so an agent running
# `canary --apply` can now block for up to ~(900 + 1800)s = 45 min; run it
# under `nohup ... &` and poll the log, never inline in a short-lived call.
DISPATCH_DRY_TIMEOUT_SECS = 900
DISPATCH_APPLY_TIMEOUT_SECS = 1800


def _run_dispatch(routing: dict, *, batch: str, label: str, apply: bool) -> tuple[int, str]:
    """`dispatch execute <routing> --batch B --label L [--apply]` (the CLI
    CONTEXT.md §3.14 freezes) as a subprocess; `(returncode, stdout +
    stderr)`. `(-1, <why>)` when it cannot run. The one dispatch seam
    `--selftest` always replaces: the selftest never spawns a process."""
    import subprocess
    import tempfile
    timeout = DISPATCH_APPLY_TIMEOUT_SECS if apply else DISPATCH_DRY_TIMEOUT_SECS
    fd, path = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(routing, f)
        cmd = [sys.executable, "-m", "tools.ingest.dispatch", "execute", path,
               "--batch", batch, "--label", label] + (["--apply"] if apply else [])
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return -1, f"(dispatch could not run: TimeoutExpired after {timeout} s)"
    except Exception as e:
        return -1, f"(dispatch could not run: {type(e).__name__}: {e})"
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def dispatch_failure_cause(returncode: int, out: str) -> str:
    """PURE: the real cause behind a dispatch run `canary_dispatch_check`
    could not parse, or that `_run_dispatch` itself could not even start
    (`returncode == -1`): the returncode plus the last ~5 non-empty lines
    of what dispatch actually printed (DS7 bug #2, 2026-10-28). A
    `_run_dispatch` failure's `out` IS its own cause line (e.g. "(dispatch
    could not run: TimeoutExpired after 900 s)"), so this always turns up
    something readable in place of the bare 'could not parse' message."""
    lines = [ln for ln in (out or "").splitlines() if ln.strip()][-5:]
    tail = " | ".join(lines) if lines else "(no output)"
    return f"rc={returncode}: {tail}"


#: Single-word first name per level, distinct so several canaries in one
# stage (one per level) never collide on name alone; last name flags the
# record as synthetic to anyone reading it in Attio.
_CANARY_FIRST_NAME = {"L4": "Casey", "L3": "Drew", "L2": "Jordan", "L1": "Riley"}
_CANARY_TITLE = {"L4": "CEO", "L3": "Head of Leasing", "L2": "Leasing Manager", "L1": "Leasing Agent"}
_CANARY_PERSONA = {"L4": "C-suite", "L3": "Head of leasing", "L2": "Leasing manager", "L1": "Leasing agent"}
_CANARY_DOMAIN = "e2e-canary.naironai.com"


def _find_canary_company(attio) -> str | None:
    from .attio import Attio
    existing = attio.resolve_by("companies", "name", canary.CANARY_COMPANY_NAME)
    return Attio.record_id(existing) if existing is not None else None


def _ensure_canary_company(attio) -> str | None:
    """Find-or-create the `Nairon E2E Canary` company (CONTEXT.md §3.14
    "Canaries": domain `e2e-canary.naironai.com`, niche `Property
    Management`, employee_range `11-50`, icp_status `In ICP`). `None` on
    any failure. Writes only through a live (`--apply`) client."""
    from .attio import Attio
    found = _find_canary_company(attio)
    if found:
        return found
    created = attio.create("companies", {
        # `niche` is `select, multi` (01-crm-schema.md); a bare string 400s
        # live ("Multi-select attribute 'niche' expects an array but
        # received a string") — DS6 caught this. `employee_range` and
        # `icp_status` are plain `select` (single), so a string is right
        # for those, matching how `write.Writer._company_values` shapes
        # the single-select fields it sets.
        "name": canary.CANARY_COMPANY_NAME, "domains": [_CANARY_DOMAIN],
        "niche": ["Property Management"], "employee_range": "11-50", "icp_status": "In ICP"})
    record = (created or {}).get("data") if isinstance(created, dict) else None
    return Attio.record_id(record) if record else None


def _find_person_by_email(attio, email: str) -> str | None:
    from .attio import Attio
    found = attio.query("people", filter={"email_addresses": email}) or []
    return Attio.record_id(found[0]) if found else None


def _create_canary_person(attio, *, seed: str, level: str, company_id: str) -> str | None:
    """Find-or-create one canary person (CONTEXT.md §3.14 "Canaries":
    single-word first name, title/persona/target_level per level, a
    distinct `slice`, `email_verification: Verified`, the e2e canary
    email). An existing person at `seed` is returned, never a second
    create (Attio people emails are unique). Value shapes mirror
    `write.Writer.write_person` exactly — `name` as a one-item list of
    first/last/full (write.py lines ~390-392), `email_addresses` a list
    (the one `email, multi` field here), `company` a one-item
    target_object/target_record_id list (write.py lines ~423-424), and
    `job_title`/`persona`/`target_level`/`slice`/`email_verification` as
    plain strings, since every one of those is `text` or a single
    `select` (01-crm-schema.md), never `select, multi`. Audited against
    that doc's type column 2026-10-28 (DS6, F22.10): the person shapes
    already matched; the sibling `_ensure_canary_company` did not
    (`niche`). `None` on any failure."""
    from .attio import Attio
    if not canary_person_address_ok(seed):
        raise ValueError(f"refusing to create an Attio person at {seed!r}: only +e2e-s<k>- "
                         f"canary addresses; seeds are never Attio people")
    existing = _find_person_by_email(attio, seed)
    if existing:
        return existing
    first = _CANARY_FIRST_NAME.get(level, "Casey")
    last = f"Canary{level}"
    values = {
        "name": [{"first_name": first, "last_name": last, "full_name": f"{first} {last}"}],
        "email_addresses": [seed],
        "job_title": _CANARY_TITLE.get(level, ""),
        "persona": _CANARY_PERSONA.get(level, ""),
        "target_level": level,
        "slice": f"e2e-canary-{level.lower()}",
        "email_verification": "Verified",
        "company": [{"target_object": "companies", "target_record_id": company_id}],
    }
    created = attio.create("people", values)
    record = (created or {}).get("data") if isinstance(created, dict) else None
    return Attio.record_id(record) if record else None


def _canary_prepare_person(*, attio, apply: bool, seed: str, level: str, label: str,
                           donor: dict) -> tuple[str | None, list[str]]:
    """Steps 1-4 of CONTEXT.md §3.14 "canary": find-or-create the canary
    company and person, render the donor's verified row onto the person
    with `_batch = label` and write the `-review` report, approve,
    enqueue. Without `--apply` (`apply=False`, a dry Attio client) it
    only READS (does the company / person exist yet?) and prints what it
    would create: nothing is written anywhere. `(record_id or None,
    [status line, ...])`; the first failure stops the chain."""
    lines: list[str] = []
    if not apply:
        company_id = _find_canary_company(attio)
        lines.append(f"canary company: found {company_id}" if company_id else
                     f"would create the company {canary.CANARY_COMPANY_NAME} ({_CANARY_DOMAIN})")
        person_id = _find_person_by_email(attio, seed)
        lines.append(f"canary person: found {seed} ({person_id})" if person_id else
                     f"would create the canary person {seed} ({level}, "
                     f"{_CANARY_TITLE.get(level, '')})")
        lines.append(f"would render donor {(donor or {}).get('record_id')} onto it with "
                     f"_batch={label}, write the {label}-review report, approve and enqueue it")
        return person_id, lines
    try:
        company_id = _ensure_canary_company(attio)
    except Exception as e:
        return None, [f"(canary company lookup/create failed: {type(e).__name__}: {e})"]
    if not company_id:
        return None, ["(could not resolve the canary company; nothing created)"]
    try:
        person_id = _create_canary_person(attio, seed=seed, level=level, company_id=company_id)
    except Exception as e:
        return None, [f"(canary person create failed: {type(e).__name__}: {e})"]
    if not person_id:
        return None, ["(could not create the canary person)"]
    lines.append(f"canary person {seed} ({person_id})")
    cid = (donor or {}).get("campaign_id") or ""
    routing = {"person_campaign": {person_id: cid}}
    try:
        from . import review as _review_mod
        provider = _provider("prod", apply=False)
        _review_mod.run(routing, attio, provider, label=f"{label}-review", apply=True,
                        email_vars={person_id: donor}, batch=label)
        lines.append(f"rendered the donor row onto {person_id} (_batch={label}), wrote the -review report")
    except Exception as e:
        lines.append(f"(render failed: {type(e).__name__}: {e})")
        return None, lines
    try:
        from . import dispatch as _dispatch_mod
        attio.merge(_dispatch_mod.PEOPLE, person_id, {_dispatch_mod.HOOK_STATUS: _dispatch_mod.APPROVED})
        lines.append(f"approved {person_id}")
    except Exception as e:
        lines.append(f"(approve failed: {type(e).__name__}: {e})")
        return None, lines
    try:
        from . import queue as _queue_mod
        outcome = _queue_mod.Queue(attio).enqueue(person_id)
        lines.append(f"enqueued {person_id} ({outcome})")
    except Exception as e:
        lines.append(f"(enqueue failed: {type(e).__name__}: {e})")
        return None, lines
    return person_id, lines


def cmd_canary(args) -> int:
    """F22.7's canary push (CONTEXT.md §3.14). `--apply` runs a dry dispatch
    then a live one, each under `DISPATCH_DRY_TIMEOUT_SECS`/
    `DISPATCH_APPLY_TIMEOUT_SECS` (900s / 1800s, DS7 bug #2) — up to ~45 min
    total, so run it under `nohup python3 -m tools.ingest.sales_campaigns
    canary ... --apply > <log> 2>&1 &` and poll the log, never inline in a
    call with a short timeout. If it prints `FAILED: canary push` with a
    `TimeoutExpired` cause, `_run_dispatch` killed the subprocess mid-run;
    it never surfaces whatever partial stdout/stderr the subprocess had
    printed before the kill, so the cause can only say the dispatch timed
    out, not whether the push already landed: read back
    `e2e-{stage}-canary` (e.g. `e2e-s2-canary`) in Smartlead/Attio before
    any retry, never retry blind."""
    stage = args.stage
    label = f"e2e-{stage}-canary"
    dispatch_label = f"{label}-dispatch"
    cids_by_name = _campaign_ids("prod")
    magnet_ids = {cids_by_name[n] for n in PROD_CAMPAIGN_NAMES if n in cids_by_name}
    provider = _provider("prod", apply=False)
    created_at: dict[str, str] = {}
    for cid in magnet_ids:
        c = provider.campaign(cid)
        if c is not None:
            created_at[cid] = (c.raw or {}).get("created_at", "")
    has_proof = _has_approved_magnet_dispatch(magnet_ids, created_at=created_at)
    donor = select_canary_donor(_stage_verified_rows(stage), _exerciser_verified_rows(stage),
                                hook_id=args.hook or "", magnet_id=args.magnet, level=args.level)
    # Cheap refusals first (F22.7's first two reasons), before anything.
    if not has_proof or donor is None:
        ok, msg = canary_guard(has_approved_magnet_dispatch=has_proof, donor_found=donor is not None,
                               address_is_e2e=True, push_count=1)
        print(msg, file=sys.stderr)
        return 2
    # The canary's one campaign: the prod magnet campaign for --level, its
    # id read off the Campaigns tab (never hard-coded), and the donor must
    # have been verified for it (see canary_campaign_refusal).
    campaign_name = _campaign_name_for_level(args.level)
    campaign_id = cids_by_name.get(campaign_name, "")
    refusal = canary_campaign_refusal(level=args.level, campaign_id=campaign_id, donor=donor)
    if refusal:
        print(refusal, file=sys.stderr)
        return 2
    seed = canary_seed_address(stage, level=args.level, magnet_id=args.magnet)
    attio = _attio_client(apply=args.apply)
    canary_rid, prep_lines = _canary_prepare_person(attio=attio, apply=args.apply, seed=seed,
                                                    level=args.level, label=label, donor=donor)
    for line in prep_lines:
        print(f"  {line}")
    if not args.apply:
        # Dry: a dry Attio client, nothing created, nothing dispatched.
        print(f"DRY RUN: nothing written. With --apply: the steps above, then dispatch execute "
              f"<one-person routing: canary -> {campaign_name} ({campaign_id}), Email, require "
              f"{', '.join(sorted(REQUIRED_VARS))}> --batch {label} --label {dispatch_label} dry "
              f"(must show 'PER-LEAD 1 would push', 0 other pushes and {seed}), then the same "
              f"with --apply")
        return 0
    if not canary_rid:
        print("REFUSED: the canary person could not be prepared; nothing dispatched",
              file=sys.stderr)
        return 2
    segment_key = _canary_segment_key(attio, canary_rid)
    routing = canary_routing_doc(record_id=canary_rid, campaign_id=campaign_id,
                                 segment_key=segment_key)
    problems = canary_routing_problems(routing, record_id=canary_rid, campaign_id=campaign_id)
    if problems:
        print(f"REFUSED: canary routing breaks dispatch's contract: {'; '.join(problems)}",
              file=sys.stderr)
        return 2
    print(f"  routing: {canary_rid} -> {campaign_name} ({campaign_id}) under segment "
          f"{segment_key!r}")
    rc, out = _run_dispatch(routing, batch=label, label=dispatch_label, apply=False)
    dry = canary_dispatch_check(out, returncode=rc, apply=False, seed=seed)
    ok, msg = canary_guard(has_approved_magnet_dispatch=has_proof, donor_found=True,
                           address_is_e2e=dry["addr_ok"], push_count=dry["per_lead"],
                           other_pushes=dry["other"])
    if not dry["ok"] or not ok:
        if not dry["ok"] and (rc == -1 or dry["msg"].startswith("could not parse")):
            print(f"REFUSED: dry dispatch: {dry['msg']} ({dispatch_failure_cause(rc, out)})",
                  file=sys.stderr)
        else:
            print(f"REFUSED: dry dispatch: {dry['msg']}" if not dry["ok"] else msg, file=sys.stderr)
        return 2
    print(f"dry: PER-LEAD {dry['per_lead']} would push · {dry['other']} other")
    rc, out = _run_dispatch(routing, batch=label, label=dispatch_label, apply=True)
    live = canary_dispatch_check(out, returncode=rc, apply=True, seed=seed)
    for ln in (out or "").splitlines():
        if ln.startswith("!!!") or ln.startswith("PER-LEAD"):
            print(f"  {ln}")
    if not live["ok"] or live["per_lead"] != 1 or not live["addr_ok"] or live["other"] != 0:
        cause = ""
        if not live["ok"] and (rc == -1 or live["msg"].startswith("could not parse")):
            cause = f" ({dispatch_failure_cause(rc, out)})"
        print(f"FAILED: canary push: {live['msg'] or 'not exactly the canary pushed'}{cause}",
              file=sys.stderr)
        return 1
    enrollment = _find_enrollment(attio, canary_rid, live["campaign_id"])
    from .attio import Attio
    enrollment_id = Attio.record_id(enrollment) if enrollment is not None else None
    if not enrollment_id:
        print(f"FAILED: {seed} pushed but no enrollment on campaign {live['campaign_id']} "
              f"read back", file=sys.stderr)
        return 1
    print(f"canary {seed} → {live['campaign'] or campaign_name} enrolled {enrollment_id}")
    return 0


# --------------------------------------------------------------------- canary-clean

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def _canary_clean_list_sources() -> list[tuple[str, str]]:
    """`[(label, slug_or_list_id)]` for the 5 lists CONTEXT.md §3.14
    "canary-clean" names: Magnet needed, replied_leads, interested_leads,
    Booked conversations, the Campaign queue. A list whose owning module
    isn't importable on this worktree yet is simply left out (never a
    crash): canary-clean is a best-effort sweep, never the first caller
    to discover another worker's module isn't merged yet."""
    out: list[tuple[str, str]] = []
    try:
        from . import magnet_list
        out.append(("Magnet needed", magnet_list.MAGNET_LIST_SLUG))
    except ImportError:
        pass
    try:
        from . import lead_lists
        out.append(("replied_leads", lead_lists.REPLIED_LIST))
        out.append(("interested_leads", lead_lists.INTERESTED_LIST))
    except ImportError:
        pass
    try:
        from . import bookings
        out.append(("Booked conversations", bookings.LIST_SLUG))
    except ImportError:
        pass
    try:
        from . import queue as _campaign_queue_mod
        out.append(("Campaign queue", _campaign_queue_mod.LIST_SLUG))
    except ImportError:
        pass
    return out


def _resolve_list_id(attio, slug_or_id: str) -> str | None:
    """`slug_or_id` is either an already-known raw list_id
    (`lead_lists.REPLIED_LIST`/`INTERESTED_LIST` are literal ids, never
    slugs) or an api_slug, resolved through `bookings.list_id` — a
    generic-despite-its-module helper every list in this codebase
    already shares (CONTEXT.md §4.1: "the patterns to mirror")."""
    if _UUID_RE.match(slug_or_id or ""):
        return slug_or_id
    from . import bookings
    return bookings.list_id(attio, slug=slug_or_id)


def _list_entries(attio, list_id: str) -> list[dict]:
    """Every entry of `list_id`, as `{entry_id, person_id}` (the same
    `POST /lists/{id}/entries/query` shape `magnet_list.show`/`bookings`
    already read, trimmed to just the two keys canary-clean needs).
    Paged exactly like `Queue._already_queued` ("reading only the first
    500 entries made a person queued past entry 500 look absent",
    queue.py:80-96): the Campaign queue alone has held about 800, so a
    single unpaged page would silently miss every canary past the
    500th and let `cmd_canary_clean` print '0 canary entries' while
    some remain."""
    out: list[dict] = []
    offset = 0
    while True:
        page = attio._request("POST", f"/lists/{list_id}/entries/query",
                              {"limit": 500, "offset": offset}).get("data") or []
        out.extend({"entry_id": (e.get("id") or {}).get("entry_id"),
                   "person_id": e.get("parent_record_id")} for e in page)
        if len(page) < 500:
            break
        offset += len(page)
    return out


def _delete_list_entry(attio, list_id: str, entry_id: str) -> None:
    attio._request("DELETE", f"/lists/{list_id}/entries/{entry_id}")


def canary_clean_targets(entries: list[dict]) -> list[dict]:
    """PURE: `entries` = `[{person_id, email, company_name, ...}]`, one
    per list entry across any of the 5 sources. Returns only the ones
    `canary.is_canary` holds for (CONTEXT.md §3.14 "canary-clean":
    "deletes list entries only when canary.is_canary holds"). The ONE
    fence every delete in `cmd_canary_clean` goes through (F26.4
    mutation-check target): a real person on any list, and an e2e-shaped
    address under a company OTHER than the canary company, are both left
    alone, whatever list they happen to be on."""
    return [e for e in entries if canary.is_canary(e.get("email"), e.get("company_name"))]


def cmd_canary_clean(args) -> int:
    attio = _attio_client(apply=False)
    from .attio import Attio
    total_targets = 0
    any_unread = False
    for label, slug_or_id in _canary_clean_list_sources():
        try:
            list_id = _resolve_list_id(attio, slug_or_id)
            if list_id is None:
                print(f"{label}: no such list yet, skipped")
                continue
            entries = _list_entries(attio, list_id)
            # ONE people lookup and ONE company lookup for the whole list,
            # never one of each per entry (an N+1 across the ~800 rows the
            # Campaign queue alone has held).
            person_ids = [e["person_id"] for e in entries if e.get("person_id")]
            people_by_id = attio.by_ids("people", person_ids) if person_ids else {}
            company_ids = {(p.get("values") or {}).get("company", [{}])[0].get("target_record_id")
                           for p in people_by_id.values()
                           if (p.get("values") or {}).get("company")}
            company_ids.discard(None)
            companies_by_id = attio.by_ids("companies", company_ids) if company_ids else {}
            enriched = []
            for e in entries:
                person = people_by_id.get(e.get("person_id"))
                if person is None:
                    continue
                email = Attio.value(person, "email_addresses")
                ref = (person.get("values") or {}).get("company") or []
                company = Attio.value(companies_by_id.get(ref[0].get("target_record_id")), "name") \
                    if ref and ref[0].get("target_record_id") else ""
                enriched.append({**e, "email": email, "company_name": company or ""})
        except Exception as ex:  # a cross-owner list this worktree can't read yet: skip, never crash
            print(f"{label}: could not read ({type(ex).__name__}: {ex}), skipped", file=sys.stderr)
            any_unread = True
            continue
        targets = canary_clean_targets(enriched)
        for t in targets:
            print(f"{'would delete' if not args.apply else 'deleting'} {label}: "
                 f"{t.get('email')} ({t['person_id']})")
            if args.apply:
                try:
                    _delete_list_entry(attio, list_id, t["entry_id"])
                except Exception as ex:
                    print(f"{label}: delete failed for {t.get('email')} "
                         f"({type(ex).__name__}: {ex})", file=sys.stderr)
        total_targets += len(targets)
    if any_unread:
        # A list this run could not read is NOT the same as a list with
        # nothing on it: "0 canary entries" is a verified all-clear, never
        # printed over a read it never actually completed.
        print("canary-clean: one or more lists could not be read; this is NOT a verified "
             "all-clear even though the readable lists found nothing", file=sys.stderr)
        return 1
    if total_targets == 0:
        print("0 canary entries")
    return 0


# -------------------------------------------------------------- exercise-plan

def exercise_label(stage: str) -> str:
    """`e2e-s1-x` / `e2e-s3-x` (CONTEXT.md §3.14 "exercise-plan": "a
    synthetic final plan, routing and facts fixture under `e2e-s1-x` (or
    `e2e-s3-x`)"). Stages 1 and 3 only: stage 2 is the real canary
    dispatch, never the exerciser (§3.14 "Canaries, exerciser, P")."""
    if stage not in ("s1", "s3"):
        raise ValueError(f"exercise_label: stage must be 's1' or 's3', got {stage!r}")
    return f"e2e-{stage}-x"


# Stage 1 runs the two phase-1 TEST hooks against the two phase-1 TEST
# magnets. Stage 3 originally swapped BOTH sides in (H93/H92 replacing
# H90/H91, magnets staying 90/91). Luka's 2026-10-29 TEST-set ruling
# (decisions.md, DS9 stage-3 AskUserQuestion: "H92 + H90 (Recommended)
# ... H91 back to Idea; H93 stays Dropped ... Magnets stay M92 + M93")
# drops H93 from the build entirely and makes M92/M93 -- not M90/M91 --
# the stage-3 TEST magnets, so stage 3 now runs H90 (Direct, the
# always-fit hook, same one s1 uses) and H92 (hiring) against magnets
# 92 and 93. Magnets are therefore per stage, same shape as the hooks
# map. Pins the pair SET each stage must exercise exactly, independent
# of whatever `outreach_copy.live_pairs()` happens to return Live at
# the moment this runs (which could, by mistake, hold more or fewer
# than 2x2 at once).
EXERCISE_PAIR_HOOKS: dict[str, tuple[str, str]] = {"s1": ("H90", "H91"), "s3": ("H90", "H92")}
EXERCISE_PAIR_MAGNETS: dict[str, tuple[str, str]] = {"s1": ("90", "91"), "s3": ("92", "93")}


def exercise_plan_pairs(stage: str, live_pairs) -> list[tuple[str, str]]:
    """PURE: exactly the Live pairs this stage must exercise (CONTEXT.md
    §3.14 "exercise-plan": "each of the 4 Live pairs", A42). `live_pairs`
    is an iterable of `(hook_id, magnet_id)` tuples (what
    `outreach_copy.OutreachCopy.live_pairs()` gives, reduced to its two
    ids — this function never needs the rest of the `Pair` object). The
    4 wanted pairs are this stage's 2 hooks x its 2 magnets (each stage
    has its own magnet pair — s1 is 90/91, s3 is 92/93 since Luka's
    2026-10-29 TEST-set ruling), in a fixed hook-then-magnet order
    (`H90x90, H90x91, H91x90, H91x91` for s1; `H90x92, H90x93, H92x92,
    H92x93` for s3); a pair this stage wants that isn't actually Live
    right now is left out of the result (CONTEXT.md: "a pair the
    exerciser can't run is listed as 'not exercised'"), never
    invented."""
    if stage not in EXERCISE_PAIR_HOOKS:
        raise ValueError(f"exercise_plan_pairs: stage must be 's1' or 's3', got {stage!r}")
    hooks = EXERCISE_PAIR_HOOKS[stage]
    magnets = EXERCISE_PAIR_MAGNETS[stage]
    live = set(live_pairs)
    wanted = [(h, m) for h in hooks for m in magnets]
    return [p for p in wanted if p in live]


def exercise_plan_not_exercised(stage: str, live_pairs) -> list[tuple[str, str]]:
    """PURE: the complement of `exercise_plan_pairs` — this stage's wanted
    pairs that are NOT actually Live right now, so `cmd_exercise_plan`
    can print the "not exercised" line CONTEXT.md §3.14 requires rather
    than silently running fewer than 4."""
    if stage not in EXERCISE_PAIR_HOOKS:
        raise ValueError(f"exercise_plan_not_exercised: stage must be 's1' or 's3', got {stage!r}")
    hooks = EXERCISE_PAIR_HOOKS[stage]
    magnets = EXERCISE_PAIR_MAGNETS[stage]
    live = set(live_pairs)
    wanted = [(h, m) for h in hooks for m in magnets]
    return [p for p in wanted if p not in live]


# H91's own `listing_days: 30-69` and H92's own `title_has: leasing agent,
# leasing consultant` (CONTEXT.md §2.4's hook table) -- the two numbers
# the exerciser's facts fixture is pinned against, so changing either
# hook's own criteria is the only way this fixture goes stale.
H91_LISTING_DAYS_RANGE: tuple[int, int] = (30, 69)
H92_TITLE_HAS: tuple[str, ...] = ("leasing agent", "leasing consultant")
# The level PREFERENCE order `exercise_pair_levels` breaks ties with,
# never a positional spread: a signal hook's pairs fit fewer levels than
# the always-fit hook's (live s1 config oc-2468ec81e7: H91x90/H91x91
# fit L4,L3,L2 only, so a positional L1 on H91x91 would be stopped by
# email1 prepare as `email1:no_pair_fits` and never exercised; the same
# holds for H92 in s3). Each pair's level comes from its OWN fit.
EXERCISE_PAIR_LEVELS: tuple[str, str, str, str] = ("L4", "L3", "L2", "L1")
_EXERCISE_LOW_LEVELS = frozenset({"L1", "L2"})


def exercise_pair_levels(pairs_with_levels) -> list[tuple[str, str | None]]:
    """PURE: one canary level per pair, each chosen from that pair's OWN
    fitting levels (the exported config's `Pair.levels`, i.e. hook.levels
    ∩ magnet.levels), never by position. `pairs_with_levels` is
    `[(pair_key, levels), ...]` in `exercise_plan_pairs`'s fixed order;
    returns `[(pair_key, level | None), ...]` in that same order, None for
    a pair no L1-L4 level fits (the caller lists it "not exercised").

    Among every assignment where each pair sits on a level it fits, the
    one picked is the minimum of, in order: (1) no pair on L1 or L2 (DS6:
    "at least one on an L1 or L2 seed"); (2) fewer distinct levels; (3) a
    higher top count on any one level (evenness); (4) the levels'
    positions in EXERCISE_PAIR_LEVELS, pair by pair (deterministic: when
    every pair fits all 4 levels this is L4, L3, L2, L1). A stage has at
    most 2 hooks x 2 magnets, so the search is at most 4^4 = 256 tuples."""
    from itertools import product
    order = {lvl: i for i, lvl in enumerate(EXERCISE_PAIR_LEVELS)}
    items = [(str(key), tuple(sorted({str(l) for l in (levels or ()) if str(l) in order},
                                     key=order.__getitem__)))
             for key, levels in pairs_with_levels]
    runnable = [(key, fits) for key, fits in items if fits]
    best: tuple = ()
    best_score = None
    for combo in product(*(fits for _key, fits in runnable)):
        counts: dict[str, int] = {}
        for lvl in combo:
            counts[lvl] = counts.get(lvl, 0) + 1
        score = (0 if _EXERCISE_LOW_LEVELS & set(combo) else 1, -len(counts),
                 max(counts.values(), default=0), tuple(order[l] for l in combo))
        if best_score is None or score < best_score:
            best, best_score = combo, score
    chosen = dict(zip((key for key, _fits in runnable), best))
    return [(key, chosen.get(key)) for key, _fits in items]


def exercise_plan_listing_days() -> int:
    """PURE: the middle of H91's listing_days range (CONTEXT.md §3.14
    "exercise-plan": "listing days in the middle of H91's range")."""
    lo, hi = H91_LISTING_DAYS_RANGE
    return (lo + hi) // 2


def exercise_plan_hiring_title() -> str:
    """PURE: H92's own title_has, first entry, title-cased (CONTEXT.md
    §3.14: "a ... hiring post whose title comes from H92's title_has")."""
    return H92_TITLE_HAS[0].title()


# The R1 facts TTL (tools/research/facts.py LISTING_TTL_DAYS; hiring.py's
# HIRING_TTL_DAYS is the same number): `expires_at = found_at + 2 days`,
# alive while today < expires_at (CONTEXT.md §3.5). Copied, never imported:
# this module never imports tools.research at module level.
EXERCISE_FACT_TTL_DAYS = 2
# The fixture's own source pages, on the canary's own domain: never a real
# firm's URL (wave 3m: the loader needs an http(s) source_url on every fact
# that isn't derived).
EXERCISE_LISTING_URL = f"https://{_CANARY_DOMAIN}/listings"
EXERCISE_HIRING_URL = f"https://{_CANARY_DOMAIN}/jobs/leasing-agent"
EXERCISE_LISTING_EVIDENCE = ("Synthetic end-to-end canary fixture written by sales_campaigns "
                             "exercise-plan; not a real listing.")
EXERCISE_HIRING_EVIDENCE = ("Synthetic end-to-end canary fixture written by sales_campaigns "
                            "exercise-plan; not a real job post.")


def exercise_plan_facts_doc(today: date, *, account_id: str, domain: str, run_id: str) -> dict:
    """PURE: the facts fixture, in the exact R1 file shape
    `tools/research/facts.py:load_facts` accepts (wave 3m: DS6 stopped all
    4 canaries `email1:bad_input ... missing keys ['source_url',
    'evidence']`): `{run_id, generated_at, facts: [{scope, account_id,
    domain, name, value, source_url, found_at, expires_at, evidence}]}`,
    every key of its `_REQUIRED`, none outside `_ALLOWED`, dates
    YYYY-MM-DD, `expires_at = found_at + EXERCISE_FACT_TTL_DAYS`.

    The listing set fits H91 (`pairs._listing_signal_met`: category
    `with_days`, a listing name, listing_days in the middle of H91's
    range); the hiring set fits H92 the way `hiring.py` writes it
    (category `hiring`, a title from H92's title_has, board LinkedIn,
    posted 3 days before `today`, inside `posted_within_days`). Every
    source_url is on the canary's own domain and every evidence says it is
    a synthetic canary fixture (CONTEXT.md §3.5, §3.14 "exercise-plan")."""
    found_at = today.isoformat()
    expires_at = (today + timedelta(days=EXERCISE_FACT_TTL_DAYS)).isoformat()
    posted_at = (today - timedelta(days=3)).isoformat()

    def row(name: str, value, url: str, evidence: str) -> dict:
        return {"scope": "account", "account_id": account_id, "domain": domain,
                "name": name, "value": str(value), "source_url": url,
                "found_at": found_at, "expires_at": expires_at, "evidence": evidence}
    lst = (EXERCISE_LISTING_URL, EXERCISE_LISTING_EVIDENCE)
    hire = (EXERCISE_HIRING_URL, EXERCISE_HIRING_EVIDENCE)
    return {"run_id": run_id, "generated_at": f"{found_at}T00:00:00Z",
            "facts": [row("listing_category", "with_days", *lst),
                      row("listing_name", "234 Canary Row", *lst),
                      row("listing_days", exercise_plan_listing_days(), *lst),
                      row("hiring_category", "hiring", *hire),
                      row("hiring_title", exercise_plan_hiring_title(), *hire),
                      row("hiring_board", "LinkedIn", *hire),
                      row("hiring_posted", posted_at, *hire)]}


_CANARY_PERSON_TAG_RE = re.compile(r"\+e2e-s\d-")


def canary_person_address_ok(email: str) -> bool:
    """PURE: True only for a CANARY address (`+e2e-s1-…`, `+e2e-s2-…`,
    `+e2e-s3-…`, CONTEXT.md §3.14/§5.3), the only addresses that may become
    Attio people. Seeds (`+e2e-d…`, `+e2e-probe…`, `+e2e-ra-…`) are never
    Attio people (F22.13): a dev send to an Attio person's address reaches
    the prod reply agent, and render-test refuses an Attio person."""
    return canary.is_e2e(email) and bool(_CANARY_PERSON_TAG_RE.search(str(email or "").lower()))


def exercise_canary_address(stage: str, level: str, pair_key: str) -> str:
    """The exerciser's canary person for one pair: `+e2e-s<k>-<lvl>-<pair>`."""
    return f"lukaeric+e2e-s{stage[-1]}-{level.lower()}-{pair_key.lower()}@naironapp.com"


def exercise_seed_address(stage: str, level: str, pair_key: str) -> str:
    """The render-test seed inbox for one pair: `+e2e-d<k>-<lvl>-<pair>`
    (CONTEXT.md §5.3 "per pair"). Never an Attio person."""
    return f"lukaeric+e2e-d{stage[-1]}-{level.lower()}-{pair_key.lower()}@naironapp.com"


def exercise_plan_assignment(stage: str, live_pairs) -> tuple[list[tuple[str, str, str]],
                                                              list[tuple[str, str, str]]]:
    """PURE: `(runnable, not_exercised)` for this stage, the ONE place the
    dry print and the pick builder both take their levels from.
    `live_pairs` is `cfg.live_pairs()` (items with `.hook_id`,
    `.magnet_id`, `.levels`). `runnable` is `[(hook_id, magnet_id,
    level)]` in `exercise_plan_pairs` order, each level from
    `exercise_pair_levels`; `not_exercised` is `[(hook_id, magnet_id,
    reason)]` for every wanted pair that isn't Live or that no level fits,
    never silently dropped."""
    live = list(live_pairs or [])
    fits = {(p.hook_id, p.magnet_id): tuple(getattr(p, "levels", ()) or ()) for p in live}
    pairs = exercise_plan_pairs(stage, list(fits))
    levels = exercise_pair_levels([(f"{h}x{m}", fits[(h, m)]) for h, m in pairs])
    runnable = [(h, m, lvl) for (h, m), (_key, lvl) in zip(pairs, levels) if lvl]
    unfit = [(h, m, f"no L1-L4 level in its fit ({','.join(fits[(h, m)]) or 'none'})")
             for (h, m), (_key, lvl) in zip(pairs, levels) if not lvl]
    missing = [(h, m, "not a Live pair right now: unticked, a side not Live, or no shared level")
               for h, m in exercise_plan_not_exercised(stage, list(fits))]
    return runnable, unfit + missing


def exercise_plan_picks(assigned: list[tuple[str, str, str]], *, account_id: str,
                        people_by_pair: dict[str, dict],
                        row_by_name: dict[str, int]) -> list[dict]:
    """PURE: one pick per Live pair (CONTEXT.md §3.14 "exercise-plan": "one
    canary person per Live pair ... each pick carries pin_pair"), in the
    real final-plan pick shape: `channel` Email, `use_case` magnet,
    `campaign_row` the int row index the plan's `allocation.groups[].rows`
    carry (`row_by_name`), `campaign_ids`, `lane`, `level`, `persona`.
    `assigned` is `[(hook_id, magnet_id, level)]` from
    `exercise_plan_assignment` (each level inside its pair's own fit). A
    pair with no canary person yet still gets a pick (blank
    `record_id`/`email`), never silently dropped."""
    picks = []
    for hook_id, magnet_id, level in assigned:
        pair_key = f"{hook_id}x{magnet_id}"
        person = people_by_pair.get(pair_key) or {}
        name = _campaign_name_for_level(level)
        picks.append({"record_id": person.get("record_id", ""), "account_id": account_id,
                      "email": person.get("email", ""), "verification": "Verified",
                      "level": level, "persona": _CANARY_PERSONA.get(level, ""),
                      "slice": f"e2e-canary-{level.lower()}", "lane": "sales", "channel": "Email",
                      "campaign_row": row_by_name.get(name),
                      "campaign_ids": [person.get("campaign_id", "")],
                      "use_case": "magnet", "use_cases": ["magnet"],
                      "company_domain": _CANARY_DOMAIN, "pin_pair": pair_key})
    return picks


def exercise_plan_final_plan_doc(*, account_id: str, domain: str, facts_path: str,
                                 picks: list[dict], row_by_name: dict[str, int]) -> dict:
    """PURE: the synthetic final plan, in the real `<date>-<batch>-final-
    plan.json` shape (`accounts`/`facts_paths`/`picks`/`allocation`). One
    canary account; `allocation.groups[].rows` carries `{row, name,
    status}` for every campaign row a pick names, so `campaign_row`
    resolves to the magnet campaign name the way every reader resolves
    it (`per_lead_picks_for_batch`, `approve_drafts.is_per_lead_pick`)."""
    groups = []
    for name, row in sorted(row_by_name.items(), key=lambda kv: kv[1]):
        n = sum(1 for p in picks if p.get("campaign_row") == row)
        if not n:
            continue
        level = next((lv for lv in LEVELS_IN_ORDER if _campaign_name_for_level(lv) == name), "")
        groups.append({"persona": _CANARY_PERSONA.get(level, ""), "row_ids": [row],
                       "size": "11-50", "rows": [{"row": row, "name": name, "status": "Live",
                                                  "quota": n, "assigned": n}]})
    return {"accounts": [{"record_id": account_id, "name": canary.CANARY_COMPANY_NAME,
                          "domain": domain, "employee_range": "11-50"}],
            "facts_paths": [facts_path], "picks": picks,
            "allocation": {"groups": groups, "walk": {}}}


def exercise_plan_routing_doc(picks: list[dict]) -> dict:
    """PURE: the synthetic routing, in the real `<date>-<batch>-final-
    routing.json` shape every reader of a batch's routing shares (sheet
    contract CONTEXT.md §3.2; `tools.ingest.dispatch.routing_people`,
    `routing_person_campaigns`, `routing_channels`,
    `routing_person_channels`): `person_campaign` (unchanged: one pick's
    own campaign id), `people` (every pick's own record id, never an
    empty string, deduped) -- the ownership guard
    `context/process/workflows/batch/reject_drafts.py`'s `clear()` reads
    exactly this list (`routing.get('people')`), and no `people` key reads
    as "unbounded" there, never "these N canaries" -- plus
    `channels`/`person_channel` (every pick is Email) and the two
    per-lead-vars keys `review.render()` also reads, both `{}` here since
    the magnet copy comes from the verified email1 file, not routing
    vars. DS6 archive (2026-10-28): the exerciser used to write only
    `person_campaign` under a `<date>-<label>-routing.json` name;
    `reject_drafts.py` and `dispatch.sh` both read
    `<date>-<label>-final-routing.json` and its `people` list --
    FileNotFoundError, then (once the file was hand-copied) every canary
    skipped 'not in the routing'."""
    person_campaign = {p["record_id"]: p["campaign_ids"][0] for p in picks
                       if p.get("record_id") and (p.get("campaign_ids") or [""])[0]}
    people = sorted({p["record_id"] for p in picks if p.get("record_id")})
    cids = sorted({cid for cid in person_campaign.values() if cid})
    return {"person_campaign": person_campaign, "people": people,
            "channels": {cid: "Email" for cid in cids},
            "person_channel": {rid: "Email" for rid in people},
            "person_vars": {}, "person_vars_expire": {}}


def _campaign_sheet_rows() -> dict[str, int]:
    """`{name: sheet row number}` off the planner Campaigns tab (row 1 is
    the header), the number a final plan's `campaign_row` carries. `{}`
    when the tab can't be read."""
    try:
        grid = _sheet_client(argparse.Namespace(apply=False)).get(f"'{CAMPAIGNS_TAB}'!A1:Z300")
    except Exception:
        return {}
    if not grid:
        return {}
    idx = header_index(grid[0])
    if "name" not in idx:
        return {}
    return {_cell(r, idx, "name").strip(): n for n, r in enumerate(grid[1:], start=2)
            if _cell(r, idx, "name").strip()}


def _repo_root() -> str:
    """The repo root (this file is `<root>/tools/ingest/sales_campaigns.py`):
    the cwd `email1 prepare` runs in, so the final plan's repo-relative
    `facts_paths` resolve the way every batch reads them."""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _repo_rel(path: str) -> str:
    """`path` relative to the repo root when it lies inside it (the form a
    final plan's `facts_paths` and v5's `--plan` carry), else absolute."""
    ab = os.path.abspath(path)
    try:
        rel = os.path.relpath(ab, _repo_root())
    except ValueError:
        return ab
    return ab if rel == os.pardir or rel.startswith(os.pardir + os.sep) else rel


def email1_prepare_argv(label: str, plan_path: str, facts_paths) -> list[str]:
    """PURE: the `python3 <argv>` of `email1 prepare` on a final plan,
    mirroring `context/process/workflows/batch/batch-to-review-v5.js` step 1
    (`email1 prepare --plan ${FINAL.plan}${FACTS_ARGS} --batch ${B} --label
    ${B}-email1`): `--plan` the final plan, ONE `--facts` per entry of
    that plan's `facts_paths` (never merged: each must stay listed in the
    plan, F8.8), `--batch` the label, `--label <label>-email1`. Wave 3m:
    DS6 ran it with `--batch` alone -> `the following arguments are
    required: --plan`."""
    argv = ["-m", "tools.research", "email1", "prepare", "--plan", str(plan_path)]
    for path in facts_paths or []:
        argv += ["--facts", str(path)]
    return argv + ["--batch", label, "--label", f"{label}-email1"]


def _run_email1_prepare(label: str, plan_path: str, facts_paths) -> tuple[int, str]:
    """`python3 <email1_prepare_argv(...)>` (W3's module) as a subprocess,
    cwd the repo root; `(returncode, output)`, `(-1, <why>)` when it cannot
    run. The seam `--selftest` replaces (never a process there)."""
    import subprocess
    try:
        proc = subprocess.run([sys.executable] + email1_prepare_argv(label, plan_path, facts_paths),
                              capture_output=True, text=True, timeout=60, cwd=_repo_root())
    except Exception as e:
        return -1, f"{type(e).__name__}: {e}"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


_EMAIL1_LEDGER_RE = re.compile(r"^email1\s+arrived (\d+)\s+passed (\d+)\s+stopped (\d+)")


def email1_prepare_summary(out: str) -> dict:
    """PURE: what `email1 prepare` printed (`email1.render`): `run_id`
    (the `run <id>` line), `prompts` (each `email1-NN.md` path), `ledger`
    (`(arrived, passed, stopped)` off the `email1  arrived N  passed N
    stopped N` line, None when absent) and `stops` (the lines under
    `-- email1 stopped, by reason --`)."""
    run_id, prompts, ledger, stops, in_stops = "", [], None, [], False
    for line in (out or "").splitlines():
        text = line.strip()
        if text.startswith("run ") and not run_id:
            run_id = text[4:].strip()
        elif text.endswith(".md") and "email1-" in os.path.basename(text):
            prompts.append(text)
        m = _EMAIL1_LEDGER_RE.match(text)
        if m:
            ledger = tuple(int(g) for g in m.groups())
        if text.startswith("-- "):
            in_stops = text.startswith("-- email1 stopped")
        elif in_stops and text and line[:1].isspace():
            stops.append(text)
        else:
            in_stops = in_stops and line[:1].isspace()
    return {"run_id": run_id, "prompts": prompts, "ledger": ledger, "stops": stops}


def cmd_exercise_plan(args) -> int:
    label = exercise_label(args.stage)
    cfg = _load_outreach_copy_config()
    pairs, missing = exercise_plan_assignment(args.stage,
                                              cfg.live_pairs() if cfg is not None else [])
    print(f"exercise-plan --stage {args.stage}: label {label}")
    plan_rows = []
    for hook_id, magnet_id, level in pairs:
        pair_key = f"{hook_id}x{magnet_id}"
        plan_rows.append((pair_key, level, exercise_canary_address(args.stage, level, pair_key),
                          exercise_seed_address(args.stage, level, pair_key)))
    for pair_key, level, person_addr, seed in plan_rows:
        print(f"  {pair_key}: pin_pair={pair_key} {level} -> canary {person_addr} · "
              f"render-test seed {seed}")
    for hook_id, magnet_id, reason in missing:
        print(f"  {hook_id}x{magnet_id}: not exercised ({reason})", file=sys.stderr)
    if pairs and not any(level in _EXERCISE_LOW_LEVELS for _h, _m, level in pairs):
        print("  note: no exercised pair fits L1 or L2 in this config (DS6 wants at least "
              "one on an L1 or L2 seed)", file=sys.stderr)
    if not pairs:
        print(f"REFUSED: no Live pair for stage {args.stage} could be resolved "
              f"(outreach copy config unreadable, or nothing Live yet)", file=sys.stderr)
        return 2
    for _pair_key, _level, person_addr, seed in plan_rows:
        # Never an Attio person at a seed address (F22.13).
        if not canary_person_address_ok(person_addr) or canary_person_address_ok(seed):
            print(f"REFUSED: {person_addr} is not a +e2e-s… canary address (seeds are never "
                  f"Attio people)", file=sys.stderr)
            return 2
    if not args.apply:
        print(f"DRY RUN: nothing written. With --apply: create the canary people above under "
              f"{canary.CANARY_COMPANY_NAME}, write the synthetic final plan/routing/facts "
              f"fixture under {label}, run email1 prepare --plan <it> --facts <it> --batch {label}; then the writer, "
              f"verifier, render (canaries only), a render-test to each pair's +e2e-d… seed and "
              f"a reply")
        return 0

    # ---- the in-scope part: one canary person per Live pair, the
    # synthetic final plan/facts/routing fixtures, and the one deterministic
    # pipeline step (`email1 prepare --plan .. --facts .. --batch <label>`)
    # this CLI can itself attempt. The writer, verifier, render, render-test
    # and reply steps that follow are live subagent calls this stdlib module
    # never makes.
    attio = _attio_client(apply=True)
    try:
        company_id = _ensure_canary_company(attio)
    except Exception as e:
        print(f"REFUSED: could not resolve the canary company ({type(e).__name__}: {e})",
              file=sys.stderr)
        return 2
    if not company_id:
        print("REFUSED: could not resolve the canary company", file=sys.stderr)
        return 2
    cids_by_name = _campaign_ids("prod")
    sheet_rows = _campaign_sheet_rows()
    row_by_name = {name: sheet_rows.get(name) or (i + 1)
                   for i, name in enumerate(PROD_CAMPAIGN_NAMES)}
    if any(name not in sheet_rows for name in PROD_CAMPAIGN_NAMES):
        print("  note: a magnet row is not on the Campaigns tab yet; the plan numbers it by "
              "position (1-4), consistent inside the plan", file=sys.stderr)
    people_by_pair: dict[str, dict] = {}
    for pair_key, level, person_addr, _seed in plan_rows:
        try:
            person_id = _create_canary_person(attio, seed=person_addr, level=level,
                                              company_id=company_id)
        except Exception as e:
            person_id = None
            print(f"  {pair_key}: could not create the canary person ({type(e).__name__}: {e})",
                  file=sys.stderr)
        people_by_pair[pair_key] = {"record_id": person_id or "", "email": person_addr,
                                    "campaign_id": cids_by_name.get(
                                        _campaign_name_for_level(level), "")}
        print(f"  {pair_key}: {'canary' if person_id else 'FAILED to create'} {person_addr} "
              f"({person_id or '-'})")

    today = date.today()
    date_str = today.isoformat()
    picks = exercise_plan_picks(pairs, account_id=company_id, people_by_pair=people_by_pair,
                                row_by_name=row_by_name)
    facts_abs = os.path.join(_research_runs_dir(), f"{date_str}-{label}-facts.json")
    # Repo-relative, the form every final plan's facts_paths carries
    # (`tools/research/runs/<date>-<label>-facts.json`); prepare runs with
    # cwd the repo root, so `--facts` and facts_paths name the same file.
    facts_rel = _repo_rel(facts_abs)
    plan_abs = os.path.join(_planner_runs_dir(), f"{date_str}-{label}-final-plan.json")
    # Real name (F22.10/DS6 archive fix): the batch tooling
    # (reject_drafts.py, dispatch.sh, sales_send.gate, batch_log.py) all
    # read `<date>-<batch>-final-routing.json`, never a bare `-routing.json`.
    routing_abs = os.path.join(_planner_runs_dir(), f"{date_str}-{label}-final-routing.json")
    facts_doc = exercise_plan_facts_doc(today, account_id=company_id, domain=_CANARY_DOMAIN,
                                        run_id=f"{date_str}-{label}-facts")
    plan_doc = exercise_plan_final_plan_doc(account_id=company_id, domain=_CANARY_DOMAIN,
                                            facts_path=facts_rel, picks=picks,
                                            row_by_name=row_by_name)
    routing_doc = exercise_plan_routing_doc(picks)
    try:
        for path, doc in ((facts_abs, facts_doc), (plan_abs, plan_doc), (routing_abs, routing_doc)):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(doc, f, indent=1)
    except OSError as e:
        print(f"REFUSED: could not write the plan/facts/routing fixture ({type(e).__name__}: {e})",
              file=sys.stderr)
        return 2
    print(f"{label}: wrote the final plan ({plan_abs}), facts ({facts_abs}) and routing "
          f"({routing_abs}) fixtures; {len(picks)} pick(s), listing_days="
          f"{exercise_plan_listing_days()}, hiring posted "
          f"{(today - timedelta(days=3)).isoformat()} titled {exercise_plan_hiring_title()!r}")
    # The plan it just wrote, repo-relative, and one --facts per entry of
    # that plan's facts_paths (wave 3m: `--batch` alone was refused
    # `the following arguments are required: --plan`).
    plan_rel = _repo_rel(plan_abs)
    facts_paths = list(plan_doc["facts_paths"])
    rc, out = _run_email1_prepare(label, plan_rel, facts_paths)
    summary = email1_prepare_summary(out)
    ledger = summary["ledger"]
    partial = ledger is not None and ledger[1] < ledger[0]
    ok = rc == 0 and not partial
    print(f"  email1 prepare --batch {label}: {'ok' if ok else 'FAILED'} (rc={rc})")
    print(f"    python3 {' '.join(email1_prepare_argv(label, plan_rel, facts_paths))}")
    if summary["run_id"]:
        print(f"    run {summary['run_id']}")
    for prompt in summary["prompts"]:
        print(f"    prompt {prompt}")
    if ledger is not None:
        print(f"    email1 arrived {ledger[0]} passed {ledger[1]} stopped {ledger[2]}")
    for stop in summary["stops"]:
        print(f"    stopped: {stop}", file=sys.stderr)
    if partial:
        print(f"  !!! {ledger[0] - ledger[1]} of {ledger[0]} canaries stopped in email1 prepare: "
              f"those pairs are not exercised (reasons above)", file=sys.stderr)
    if rc != 0:
        tail = [ln for ln in (out or "").splitlines() if ln.strip()][-1:]
        if tail:
            print(f"    {tail[0]}", file=sys.stderr)
    print(f"  remaining (live writer/verifier subagents, run by hand or by the loop, never by "
          f"this CLI alone): the real writer, verifier, render (canaries only), a render-test "
          f"to each pair's +e2e-d{args.stage[-1]}-… seed above, and a reply")
    return 0 if ok else 1


# --------------------------------------------------------------------- selftest

def _fake_sheet_grid() -> list[list[str]]:
    header = ["name", "Status", "Approach", "copy-angle", "Department", "niche", "sub-niche",
             "target_level", "persona", "Employee_range", "required vars", "channel",
             "Share %", "Fallback", "Smartlead id"]
    rows = [
        ["sales/Leasing/L4/C-suite/11-250/slow-listing", "Live", "sales", "slow-listing",
         "Leasing", "Property Management", "third_party_pm", "L4", "C-suite", "11-250",
         "firstName, listing_name, outreach_hook", "Email", "0.4", "", "4086413"],
        ["sales/Leasing/L3/Head/11-250/slow-listing", "Live", "sales", "slow-listing",
         "Leasing", "Property Management", "third_party_pm", "L3", "Head", "11-250",
         "firstName, listing_name, outreach_hook", "Email", "0.3", "", "4086414"],
        ["sales/Leasing/L2/Manager/11-250/slow-listing", "Live", "sales", "slow-listing",
         "Leasing", "Property Management", "third_party_pm", "L2", "Manager", "11-250",
         "firstName, listing_name, outreach_hook", "Email", "0.3", "", "4086415"],
        ["sales/Leasing/L1/Agent/11-250/intro", "Live", "sales", "intro",
         "Leasing", "Property Management", "third_party_pm", "L1", "Agent", "11-250",
         "firstName", "Email", "0.5", "", "4086416"],
    ]
    return [header] + rows


class _FakeSheet:
    def __init__(self, grid):
        self.grid = [list(r) for r in grid]
        self.writes = []
        self.dry_run = False

    @staticmethod
    def _col_idx(letters: str) -> int:
        n = 0
        for ch in letters:
            n = n * 26 + (ord(ch) - 64)
        return n - 1

    @staticmethod
    def _parse_a1(a1: str):
        """`(col1_idx, row1, col2_idx_or_None, row2_or_None)`, 0-based
        columns, 1-based rows. `None`s mean "a single cell", not a range,
        which is the one ambiguity a bare `:`-less A1 address has."""
        import re
        m = re.match(r".*!([A-Z]+)(\d+)(?::([A-Z]*)(\d*))?$", a1)
        if not m:
            return None
        col1 = _FakeSheet._col_idx(m.group(1))
        row1 = int(m.group(2))
        if not m.group(3) and not m.group(4):
            return col1, row1, None, None
        col2 = _FakeSheet._col_idx(m.group(3)) if m.group(3) else col1
        row2 = int(m.group(4)) if m.group(4) else row1
        return col1, row1, col2, row2

    def get(self, a1):
        parsed = self._parse_a1(a1)
        if parsed is None:
            return self.grid
        col1, row1, col2, row2 = parsed
        if col2 is None:
            # a single cell
            if row1 - 1 >= len(self.grid):
                return []
            row = self.grid[row1 - 1]
            return [[row[col1] if col1 < len(row) else ""]]
        return [list(r) for r in self.grid[row1 - 1:row2]]

    def update(self, a1, values):
        parsed = self._parse_a1(a1)
        col1, row1 = (parsed[0], parsed[1]) if parsed else (0, len(self.grid) + 1)
        row0 = row1 - 1
        single_cell = parsed is not None and parsed[2] is None
        for i, row in enumerate(values):
            while len(self.grid) <= row0 + i:
                self.grid.append([])
            if single_cell:
                while len(self.grid[row0 + i]) <= col1:
                    self.grid[row0 + i].append("")
                self.grid[row0 + i][col1] = row[0]
            else:
                self.grid[row0 + i] = list(row)
        self.writes.append((a1, values))


class _FakeProvider:
    """A tiny stand-in for SmartleadProvider, enough for inspect/readback/
    unpush/activate selftest coverage, never a network call."""

    def __init__(self):
        from .provider import Campaign, Schedule, Step, Variant
        self._campaigns = {
            "4086413": Campaign(id="4086413", name="sales/Leasing/L4/C-suite/11-250/slow-listing",
                               status="active", steps=(), senders=tuple(f"s{i}@x.com" for i in range(138)),
                               bcc=("luka+crm@riverwelldata.com",), text_only=True,
                               schedule=Schedule(timezone="America/Detroit", start="09:00", end="18:00")),
            "9000001": Campaign(
                id="9000001", name="sales/Leasing/L4/C-suite/11-250/magnet", status="draft",
                steps=(Step(delay_after_days=3, variants=(Variant("{{subject_1}}", "{{email_1}}"),)),
                      Step(delay_after_days=5, variants=(Variant("", "{{email_2}}"),)),
                      Step(delay_after_days=0, variants=(Variant("", "{{email_3}}"),))),
                senders=tuple(f"s{i}@x.com" for i in range(138)), bcc=("luka+crm@riverwelldata.com",),
                text_only=True, schedule=Schedule(timezone="America/Detroit", start="10:00", end="18:00"),
                # No `lead_count` key here on purpose: the real Smartlead
                # `GET /campaigns/{id}` response never has one either
                # (PROBE-0, 2026-10-28, LIVE BUG #3). `_lead_totals` below
                # is what the leads-listing probe answers instead.
                raw={"created_at": "2026-10-26T00:00:00Z"}),
        }
        self._leads = {}  # email -> {"id": str, "custom_fields": dict, "cid": str, "status": str}
        self._lead_totals: dict[str, int] = {}  # cid -> total_leads the leads-listing probe answers
        self._message_history: dict[str, list[dict]] = {}  # lead_id -> message-history rows
        self._last_add_lead: dict | None = None
        self.calls = []
        self.dry_run = False
        self.api_key = "fake"

    def campaign(self, cid):
        return self._campaigns.get(str(cid))

    def _resolve_lead_id(self, email):
        row = self._leads.get(email)
        return row["id"] if row else None

    def _request(self, method, path, params=None, body=None):
        self.calls.append((method, path, params, body))
        if method == "GET" and path == "/leads/":
            row = self._leads.get((params or {}).get("email"))
            if not row:
                return {"data": []}
            return {"data": [{"id": row["id"], "custom_fields": row["custom_fields"],
                              "campaign_lead_map": [{"campaign_id": row["cid"],
                                                     "status": row["status"]}]}]}
        if method == "GET" and path.endswith("/message-history"):
            # path shape: /campaigns/{cid}/leads/{lead_id}/message-history
            lead_id = path.strip("/").split("/")[3] if path.count("/") >= 4 else None
            return {"history": self._message_history.get(lead_id, [])}
        parts = path.strip("/").split("/")
        if method == "GET" and len(parts) == 3 and parts[0] == "campaigns" and parts[2] == "leads":
            # `_lead_count`'s one-call probe: /campaigns/{cid}/leads?
            # offset=0&limit=1 -> {"total_leads": N}, the shape the real
            # Smartlead endpoint answers with (PROBE-0, LIVE BUG #3).
            return {"total_leads": self._lead_totals.get(parts[1], 0), "data": [],
                   "limit": (params or {}).get("limit"), "offset": (params or {}).get("offset")}
        return {"ok": True}

    def add_lead(self, cid, lead):
        cv = dict(lead.get("custom_variables") or {})
        cf = {}
        for k, v in cv.items():
            cf[k] = html_field(v) if k in ("email_1", "email_2", "email_3") else v
        self._leads[lead["email"]] = {"id": f"lead-{len(self._leads) + 1}", "custom_fields": cf,
                                      "cid": str(cid), "status": "INPROGRESS"}
        self._last_add_lead = dict(lead)  # the raw payload, for callers that check
        return True                       # first_name/last_name/company_name landed too

    def delete_lead(self, cid, email):
        self._leads.pop(email, None)
        return True

    def campaigns_holding(self, emails):
        out = {}
        for e in emails:
            row = self._leads.get(e)
            if row:
                out[e.strip().lower()] = {row["cid"]}
        return out

    def lead_status_counts(self, cid):
        counts: dict[str, int] = {}
        for row in self._leads.values():
            if row["cid"] == str(cid):
                counts[row["status"]] = counts.get(row["status"], 0) + 1
        return counts

    def resume_lead(self, cid, email):
        self.calls.append(("resume", cid, email))
        if email in self._leads:
            self._leads[email]["status"] = "INPROGRESS"
        return True

    def pause_lead(self, cid, email):
        self.calls.append(("pause", cid, email))
        if email in self._leads:
            self._leads[email]["status"] = "PAUSED"
        return True

    def activate(self, cid):
        c = self._campaigns[str(cid)]
        import dataclasses
        self._campaigns[str(cid)] = dataclasses.replace(c, status="active")


class _FakeAttio:
    """A tiny stand-in for `attio.Attio`, enough for this module's own
    `--selftest` coverage of inspect/unpush/readback/render-test: never a
    network call, never requires `ATTIO_API_KEY`. `people`/`enrollments`
    are plain Attio-shaped records; `query`/`by_ids` read them, `merge`
    mutates them in place and is recorded onto `.merges`."""

    def __init__(self, people=(), enrollments=(), companies=()):
        self.people = [dict(p) for p in people]
        self.enrollments = [dict(e) for e in enrollments]
        self.companies = [dict(c) for c in companies]
        self.merges = []
        self.creates = []
        self.dry_run = False

    def resolve_by(self, object_name, attribute, value):
        from .attio import Attio
        source = {"people": self.people, "companies": self.companies}.get(object_name, [])
        return next((r for r in source if Attio.value(r, attribute) == value), None)

    def create(self, object_name, values):
        self.creates.append((object_name, dict(values)))
        rid = f"new-{object_name}-{len(self.creates)}"
        record = {"id": {"record_id": rid}, "values": {
            k: ([{"email_address": v[0]}] if k == "email_addresses" and isinstance(v, list)
                else [{"value": v}]) for k, v in values.items()}}
        {"people": self.people, "companies": self.companies}.get(object_name, self.enrollments).append(record)
        return {"data": record}

    def query(self, object_name, filter=None, limit=None):
        from .attio import Attio
        filt = filter or {}
        if object_name == "people":
            email = str(filt.get("email_addresses") or "").strip().lower()
            if not email:
                return list(self.people)
            return [p for p in self.people if Attio.value(p, "email_addresses") == email]
        if object_name == "campaign_enrollments":
            person_ref = (filt.get("person") or {}).get("target_record_id")
            return [e for e in self.enrollments
                   if ((e.get("values") or {}).get("person") or [{}])[0].get("target_record_id")
                   == person_ref]
        return []

    def by_ids(self, object_name, ids):
        from .attio import Attio
        wanted = set(ids)
        source = {"people": self.people, "companies": self.companies}.get(
            object_name, self.enrollments)
        return {Attio.record_id(r): r for r in source if Attio.record_id(r) in wanted}

    def merge(self, object_name, record_id, values):
        self.merges.append((object_name, record_id, dict(values)))
        target = self.enrollments if object_name == "campaign_enrollments" else self.people
        for r in target:
            if r.get("id", {}).get("record_id") == record_id:
                r.setdefault("values", {})
                for k, v in values.items():
                    r["values"][k] = [{"value": v, "option": {"title": v}}]


class _SchemaCheckingAttio:
    """A stricter fake than `_FakeAttio` above, for one job: enforce
    Attio's own write-shape rule so `--selftest` catches what `_FakeAttio`
    cannot (it never validates). DS6 hit this live (F22.10): `POST
    /objects/companies/records -> 400: ... validation_type ...
    Multi-select attribute 'niche' expects an array but received a
    string` — `_ensure_canary_company` had written `niche` as a bare
    string. Per `context/process/01-crm-schema.md`'s type column, a
    `select, multi` (or other multi-value) attribute must be a list;
    everything else here is a plain `select`/`text` and is accepted as
    given, string or not. `resolve_by`/`query` always report nothing
    found, so both `_ensure_canary_company` and `_create_canary_person`
    always reach `create()`. Never a network call."""

    #: (object, slug) for every multi-value attribute the two canary
    #: create functions can write (01-crm-schema.md: companies.niche,
    #: companies.sub_niche and companies.domains are `select`/`domain`,
    #: multi; people.email_addresses is `email`, multi).
    MULTISELECT = {("companies", "niche"), ("companies", "sub_niche"),
                   ("companies", "domains"), ("people", "email_addresses")}

    def __init__(self):
        self.creates = []

    def resolve_by(self, object_name, attribute, value):
        return None

    def query(self, object_name, filter=None, limit=None):
        return []

    def create(self, object_name, values):
        from .attio import AttioError
        for slug, value in values.items():
            if (object_name, slug) in self.MULTISELECT and not isinstance(value, list):
                raise AttioError(
                    f"POST /objects/{object_name}/records -> 400: "
                    f'{{"validation_type": "value", "message": "Multi-select attribute '
                    f"'{slug}' expects an array but received a string\"}}")
        self.creates.append((object_name, dict(values)))
        rid = f"schema-check-{object_name}-{len(self.creates)}"
        return {"data": {"id": {"record_id": rid}, "values": dict(values)}}


def _fixture_person(rid: str, email: str, *, send_vars: dict | None = None,
                    review_email: str = "", job_title: str = "", target_level: str = "",
                    hook_status: str = "", first_name: str = "", last_name: str = "",
                    company_id: str = "") -> dict:
    values = {
        "email_addresses": [{"email_address": email}],
        "send_vars": [{"value": json.dumps(send_vars or {})}],
        "review_email": [{"value": review_email}],
    }
    if job_title:
        values["job_title"] = [{"value": job_title}]
    if target_level:
        values["target_level"] = [{"option": {"title": target_level}}]
    if hook_status:
        values["hook_status"] = [{"option": {"title": hook_status}}]
    if first_name or last_name:
        values["name"] = [{"first_name": first_name, "last_name": last_name}]
    if company_id:
        values["company"] = [{"target_record_id": company_id}]
    return {"id": {"record_id": rid}, "values": values}


def _fixture_enrollment(rid: str, person_id: str, *, smartlead_campaign_id: str,
                        outcome: str = "Active") -> dict:
    return {"id": {"record_id": rid}, "values": {
        "person": [{"target_record_id": person_id}],
        "smartlead_campaign_id": [{"value": smartlead_campaign_id}],
        "outcome": [{"option": {"title": outcome}}],
    }}


def _fake_sales_send_module():
    import types
    m = types.ModuleType("tools.ingest.sales_send")
    m.PER_LEAD_VARS = REQUIRED_VARS

    def _per_lead_vars(review_email_text, send_vars):
        parsed = parse_review_email_fallback(review_email_text)
        if parsed is None:
            raise ValueError("review_email does not parse")
        subject, body = parsed
        return {"subject_1": subject, "email_1": body,
               "email_2": send_vars.get("email_2", ""), "email_3": send_vars.get("email_3", "")}
    m.per_lead_vars = _per_lead_vars
    return m


#: Every live seam in this module: `selftest()` replaces each one for the
# whole run (a stand-in returning nothing, or raising), so a check that
# forgets to install its own fake fails loudly instead of reaching a
# sheet, Attio, Smartlead, S3, the repo's run directories or a process.
_SELFTEST_RAISING_SEAMS = ("_sheet_client", "_attio_client", "_provider", "_s3_get_json",
                           "_s3_put_json", "_run_dispatch", "_run_email1_prepare",
                           "_magnet_needed_entry", "_magnet_needed_sync")


#: The real seam functions while `selftest()` runs, for the few checks
# that test a seam's own (offline) logic, e.g. `_campaign_ids('dev')`.
_SELFTEST_REAL: dict = {}


def selftest() -> list[str]:
    """Fully offline (CONTEXT.md §6.1 "No network in unit tests"): no
    sheet, Attio, Smartlead or S3 call, no subprocess, and never a read of
    the real `runs/` directories, whatever the environment holds."""
    import shutil
    import subprocess
    import tempfile

    def _offline(name):
        def _refuse(*a, **k):
            raise RuntimeError(f"sales_campaigns selftest is offline: {name} was not faked")
        return _refuse
    empty = tempfile.mkdtemp(prefix="sales-campaigns-selftest-")
    seams = {name: _offline(name) for name in _SELFTEST_RAISING_SEAMS}
    seams.update({"_campaign_ids": lambda env: {}, "_campaign_sheet_rows": lambda: {},
                  "_runs_dir": lambda: empty, "_planner_runs_dir": lambda: empty,
                  "_research_runs_dir": lambda: empty})
    saved = {name: globals()[name] for name in seams}
    saved_sp = (subprocess.run, subprocess.Popen)
    from . import report as _report_mod
    saved_report_dir = _report_mod.RUNS_DIR
    # Any run report a code path under test writes lands in the tempdir,
    # never in the repo's tools/*/runs.
    _report_mod.RUNS_DIR = empty
    globals().update(seams)
    _SELFTEST_REAL.update(saved)
    subprocess.run, subprocess.Popen = _offline("subprocess.run"), _offline("subprocess.Popen")
    try:
        return _selftest_checks()
    finally:
        globals().update(saved)
        _SELFTEST_REAL.clear()
        _report_mod.RUNS_DIR = saved_report_dir
        subprocess.run, subprocess.Popen = saved_sp
        shutil.rmtree(empty, ignore_errors=True)


def _selftest_checks() -> list[str]:
    import io
    import contextlib as _ctx
    failures: list[str] = []

    def check(label: str, got, want) -> None:
        if got != want:
            failures.append(f"{label}\n     got  {got!r}\n     want {want!r}")

    # ---- rows
    grid = _fake_sheet_grid()
    new_rows, refused = build_new_rows(grid)
    check("rows: 4 new rows built, none refused", (len(new_rows), refused), (4, []))
    check("rows: L4 magnet copies share/persona/fallback from the L4 slow-listing donor",
          (new_rows[0]["name"], new_rows[0]["share"], new_rows[0]["persona"], new_rows[0]["fallback"]),
          ("sales/Leasing/L4/C-suite/11-250/magnet", "0.4", "C-suite",
           "content/Leasing/L4/C-suite/11-250/advice"))
    check("rows: L1 magnet copies from intro (its only donor), not slow-listing",
          (new_rows[3]["name"], new_rows[3]["share"]),
          ("sales/Leasing/L1/Agent/11-250/magnet", "0.5"))
    check("rows: required vars are the 4 per-lead tokens, comma-joined",
          new_rows[0]["required_vars"], "subject_1, email_1, email_2, email_3")
    already = [row[:] for row in grid]
    already.append(["sales/Leasing/L4/C-suite/11-250/magnet"] + [""] * 14)
    _, refused2 = build_new_rows(already)
    check("rows: an existing magnet name refuses the WHOLE append",
          refused2, ["sales/Leasing/L4/C-suite/11-250/magnet"])
    values = render_row_values(new_rows[0], grid[0])
    idx = header_index(grid[0])
    check("render_row_values: name lands in the 'name' column",
          values[idx["name"]], "sales/Leasing/L4/C-suite/11-250/magnet")
    check("render_row_values: Smartlead id column is left blank (campaign_reconcile fills it)",
          values[idx["smartlead_id"]], "")

    # ---- status
    live_grid = [list(r) for r in grid]
    live_grid.append(["sales/Leasing/L4/C-suite/11-250/magnet", "Planning"] + [""] * 13)
    updates = status_updates(live_grid, to="Live", archive_legacy=True)
    names_touched = {live_grid[row_num - 1][idx["name"]] for row_num, _, _ in updates}
    check("status: flips the one magnet row to Live and all 4 legacy rows to Archived",
          (len(updates), "sales/Leasing/L4/C-suite/11-250/magnet" in names_touched,
           sum(1 for _, _, v in updates if v == "Archived")),
          (5, True, 4))
    check("status is pure: re-running against the same unmodified grid gives the same answer",
          status_updates(live_grid, to="Live", archive_legacy=True), updates)
    check("status: the untouched Planning magnet row needs no write at all "
          "(status_updates never emits a no-op)",
          status_updates(live_grid, to="Planning", archive_legacy=False), [])
    check("LEGACY_ARCHIVE_NAMES is the 5 legacy rows, listing-named included "
          "(the PRD: 'the 5 legacy email sales rows go to Archived')",
          sorted(LEGACY_ARCHIVE_NAMES),
          sorted(["sales/Leasing/L4/C-suite/11-250/slow-listing",
                 "sales/Leasing/L4/C-suite/11-250/listing-named",
                 "sales/Leasing/L3/Head/11-250/slow-listing",
                 "sales/Leasing/L2/Manager/11-250/slow-listing",
                 "sales/Leasing/L1/Agent/11-250/intro"]))
    # The base fixture grid has only 4 legacy rows; add the 5th
    # (listing-named) by hand so the fix actually gets exercised, not
    # just the 4 the fixture happened to already carry (the bug this
    # catches: a fixture with only 4 legacy rows can "pass" either way).
    five_legacy_grid = [list(r) for r in live_grid]
    five_legacy_grid.append(["sales/Leasing/L4/C-suite/11-250/listing-named", "Live"] + [""] * 13)
    five_updates = status_updates(five_legacy_grid, to="Live", archive_legacy=True)
    five_touched = {five_legacy_grid[row_num - 1][idx["name"]] for row_num, _, _ in five_updates}
    check("status --archive-legacy archives listing-named too, not just its 4 siblings",
          "sales/Leasing/L4/C-suite/11-250/listing-named" in five_touched, True)
    check("status --archive-legacy archives all 5 legacy rows when all 5 are on the tab",
          sum(1 for _, _, v in five_updates if v == "Archived"), 5)

    # ---- cmd_rows / cmd_status end to end, against a _FakeSheet (read-back included)
    real_sheet_client = _sheet_client
    fake_sheet = _FakeSheet(_fake_sheet_grid())
    globals()["_sheet_client"] = lambda args: fake_sheet
    try:
        buf_rows = io.StringIO()
        with _ctx.redirect_stdout(buf_rows), _ctx.redirect_stderr(buf_rows):
            rc = cmd_rows(argparse.Namespace(apply=True))
            rc_again = cmd_rows(argparse.Namespace(apply=True))
        check("cmd_rows --apply exits 0 and appends+reads back 4 rows",
              (rc, len(fake_sheet.grid), len(fake_sheet.writes)), (0, 9, 1))
        check("cmd_rows is refused the second time (names now exist), saying so",
              (rc_again, "REFUSED: already on the tab" in buf_rows.getvalue()), (2, True))

        status_sheet = _FakeSheet(_fake_sheet_grid())
        status_sheet.grid.append(["sales/Leasing/L4/C-suite/11-250/magnet", "Planning"] + [""] * 13)
        globals()["_sheet_client"] = lambda args: status_sheet
        with _ctx.redirect_stdout(io.StringIO()):
            rc2 = cmd_status(argparse.Namespace(to="Live", archive_legacy=True, apply=True))
        flipped_status_col = header_index(status_sheet.grid[0])["status"]
        check("cmd_status --apply flips the magnet row to Live and all 4 legacy rows Archived",
              (rc2, status_sheet.grid[5][flipped_status_col], status_sheet.grid[1][flipped_status_col]),
              (0, "Live", "Archived"))
    finally:
        globals()["_sheet_client"] = real_sheet_client

    # ---- inspect
    from .provider import Campaign, Schedule, Step, Variant
    c = Campaign(id="9000001", name="sales/Leasing/L4/C-suite/11-250/magnet", status="draft",
                steps=(Step(delay_after_days=3, variants=(Variant("{{subject_1}}", "{{email_1}}"),)),
                      Step(delay_after_days=5, variants=(Variant("", "{{email_2}}"),)),
                      Step(delay_after_days=0, variants=(Variant("", "{{email_3}}"),))),
                senders=("a@x.com", "b@x.com"), bcc=("luka+crm@riverwelldata.com",), text_only=True,
                link_tracking=False, open_tracking=False,
                schedule=Schedule(timezone="America/Detroit", start="10:00", end="18:00"))
    view = view_from_campaign(c)
    check("view_from_campaign: delays in order", view.delays, (3, 5, 0))
    check("view_from_campaign: subjects (only step 1 has one)",
          view.subjects, ("{{subject_1}}", "", ""))
    check("view_from_campaign: plain_text True, tracking off",
          (view.plain_text, view.tracking_off), (True, True))
    line = format_inspect_line(view, baseline_senders=("a@x.com", "c@x.com"))
    check("format_inspect_line: status upper-cased", "status DRAFT" in line, True)
    check("format_inspect_line: delays printed as a list", "delays [3, 5, 0]" in line, True)
    check("format_inspect_line: senders count and diff vs baseline (b and c differ: 2)",
          "senders 2 (diff vs 4086413: 2)" in line, True)
    check("format_inspect_line: bcc/plain_text/tracking/window all present",
          all(s in line for s in ("bcc luka+crm@riverwelldata.com", "plain_text True", "tracking off",
                                 "window 10:00-18:00 America/Detroit")),
          True)

    # ---- dev_campaign_configs, _campaign_ids(env), _activate_dev
    dev_configs = dev_campaign_configs("dev-sender@naironapp.com")
    check("dev_campaign_configs: all 4 dev-e2e names are built",
          set(dev_configs), set(DEV_CAMPAIGN_NAMES))
    check("dev_campaign_configs: the 3-step magnet/unpush-check/readback-check twins "
          "use PROBE-0's [0, 0, 0] delays, never [3, 5, 0]",
          all(tuple(s.delay_after_days for s in dev_configs[n]["steps"]) == (0, 0, 0)
             for n in (DEV_MAGNET_CAMPAIGN, DEV_UNPUSH_CHECK_CAMPAIGN, DEV_READBACK_CHECK_CAMPAIGN)),
          True)
    check("dev_campaign_configs: render-check is its own one-step, combined-body twin, "
          "the exact byte-for-byte body CONTEXT.md §3.11 freezes (not just the 3 tokens "
          "present somewhere in it)",
          (len(dev_configs[DEV_RENDER_CHECK_CAMPAIGN]["steps"]),
           dev_configs[DEV_RENDER_CHECK_CAMPAIGN]["steps"][0].variants[0].body),
          (1, "{{email_1}}\n\n--- email 2 ---\n\n{{email_2}}\n\n--- email 3 ---\n\n{{email_3}}"))

    old_env = dict(os.environ)
    try:
        os.environ.pop("SALES_DEV_CAMPAIGNS_JSON", None)
        _real_campaign_ids_dev = _SELFTEST_REAL.get("_campaign_ids", _campaign_ids)
        check("_campaign_ids('dev') with no env var exported: empty, never a sheet read",
              _real_campaign_ids_dev("dev"), {})
        os.environ["SALES_DEV_CAMPAIGNS_JSON"] = json.dumps(
            {DEV_MAGNET_CAMPAIGN: "9100001", DEV_READBACK_CHECK_CAMPAIGN: "9100002"})
        check("_campaign_ids('dev') reads SALES_DEV_CAMPAIGNS_JSON, never the prod sheet",
              _real_campaign_ids_dev("dev"),
              {DEV_MAGNET_CAMPAIGN: "9100001", DEV_READBACK_CHECK_CAMPAIGN: "9100002"})
        os.environ["SALES_DEV_CAMPAIGNS_JSON"] = "not json"
        check("_campaign_ids('dev') with unparseable JSON in the env var: empty, never a crash",
              _real_campaign_ids_dev("dev"), {})
        try:
            _campaign_ids_strict("dev")
            strict_dev = "no raise"
        except CampaignIdsUnreadable as e:
            strict_dev = str(e).startswith("SALES_DEV_CAMPAIGNS_JSON is not JSON")
        check("_campaign_ids_strict('dev') with unparseable JSON RAISES naming the env var",
              strict_dev, True)
    finally:
        os.environ.clear()
        os.environ.update(old_env)

    dev_provider = _FakeProvider()
    import dataclasses as _dc
    dev_provider._campaigns["9000001"] = _dc.replace(dev_provider._campaigns["9000001"],
                                                      name=DEV_MAGNET_CAMPAIGN, status="draft")
    dev_provider._campaigns["9000002"] = _dc.replace(dev_provider._campaigns["9000001"],
                                                      id="9000002", name=DEV_UNPUSH_CHECK_CAMPAIGN,
                                                      status="draft")
    dev_provider._campaigns["9000003"] = _dc.replace(dev_provider._campaigns["9000001"],
                                                      id="9000003", name=DEV_READBACK_CHECK_CAMPAIGN,
                                                      status="draft")
    real_provider3, real_campaign_ids3 = _provider, _campaign_ids
    globals()["_provider"] = lambda env, **k: dev_provider
    globals()["_campaign_ids"] = lambda env: ({DEV_MAGNET_CAMPAIGN: "9000001",
                                               DEV_UNPUSH_CHECK_CAMPAIGN: "9000002",
                                               DEV_READBACK_CHECK_CAMPAIGN: "9000003"}
                                              if env == "dev" else {})  # render-check: no id yet, on purpose
    try:
        with _ctx.redirect_stdout(io.StringIO()):
            rc_ad = _activate_dev(argparse.Namespace(apply=True))
        check("_activate_dev: activates magnet and readback-check...",
              (dev_provider.campaign("9000001").status, dev_provider.campaign("9000003").status),
              ("active", "active"))
        check("...but never unpush-check, even on a bulk activate (CONTEXT.md §3.11: "
              "it stays DRAFTED on purpose)",
              dev_provider.campaign("9000002").status, "draft")
        check("_activate_dev exits 0 and never crashes on the one name with no id yet "
              "(render-check, blank in this test's _campaign_ids)",
              rc_ad, 0)
    finally:
        globals()["_provider"], globals()["_campaign_ids"] = real_provider3, real_campaign_ids3

    # ---- _inspect_lead: the lead's OWN campaign, never the first in dict order
    lead_provider = _FakeProvider()
    lead_review = "Subject: leasing at Atrium\n\nHi Bob,\n\nhook line. magnet line.\n\nBest,\nLuka"
    lead_sv = {"_campaign": "sales/Leasing/L4/C-suite/11-250/magnet",
              "subject_1": "leasing at Atrium",
              "email_1": "Hi Bob,\n\nhook line. magnet line.\n\nBest,\nLuka",
              "email_2": "", "email_3": ""}
    lead_person = _fixture_person("p1", "bob@acmepm.com", send_vars=lead_sv, review_email=lead_review)
    lead_attio = _FakeAttio(people=[lead_person])
    # ids_by_name deliberately puts the OTHER campaign (4086413, where this
    # lead is NOT) first: the old bug read whichever name came first in
    # dict order, since `provider._resolve_lead_id(email)` alone proves
    # only that the lead exists SOMEWHERE, not in which named campaign.
    lead_ids_by_name = {"sales/Leasing/L4/C-suite/11-250/slow-listing": "4086413",
                       "sales/Leasing/L4/C-suite/11-250/magnet": "9000001"}
    lead_provider.add_lead("9000001", {"email": "bob@acmepm.com",
                                       "custom_variables": {"subject_1": lead_sv["subject_1"],
                                                            "email_1": lead_sv["email_1"],
                                                            "email_2": "", "email_3": ""}})
    buf = io.StringIO()
    with _ctx.redirect_stdout(buf):
        _inspect_lead(lead_provider, lead_attio, "bob@acmepm.com", lead_ids_by_name)
    out = buf.getvalue()
    check("_inspect_lead: names the campaign the lead is ACTUALLY in "
          "(sales/.../magnet), not the first id in ids_by_name's dict order "
          "(sales/.../slow-listing)",
          "sales/Leasing/L4/C-suite/11-250/magnet" in out
          and "slow-listing" not in out,
          True)
    check("_inspect_lead: prints ACTIVE (our vocabulary), never Smartlead's own "
          "INPROGRESS word and never the campaign's own status",
          "ACTIVE" in out and "INPROGRESS" not in out and "DRAFT" not in out,
          True)
    check("_inspect_lead: prints all 4 field-equal lines, all equal for a clean push "
          "(named 'equal'/'differs', never Python's True/False)",
          (out.count(" equal"), out.count(" differs")), (4, 0))
    buf2 = io.StringIO()
    with _ctx.redirect_stdout(buf2):
        _inspect_lead(lead_provider, lead_attio, "nobody@x.com", lead_ids_by_name)
    check("_inspect_lead: an unknown email reports plainly, not found in any named campaign",
          buf2.getvalue(), "nobody@x.com · not found in any named campaign\n")

    # ---- _inspect_lead --env dev (verifier finding 2b, F15.11): an e2e
    # seed has no Attio person at all, so `inspect --env dev --lead <seed>`
    # must resolve send_vars/review_email from the dev overlay instead.
    # Attio is a FakeAttio with no people in it: a regression that falls
    # through to the Attio branch reads back "not found" and every field
    # DIFFERS, failing the check below cleanly rather than crashing.
    insp_dev_email = "bob+e2e-d1-004@naironapp.com"
    insp_dev_sv = {"_hook_id": "H1", "_magnet_id": "24", "_config_version": "v1",
                  "email_2": "dev e2", "email_3": "dev e3"}
    insp_dev_review = "Subject: dev subj\n\ndev body line."
    insp_dev_entry = {"email": insp_dev_email, "send_vars": insp_dev_sv,
                      "review_email": insp_dev_review}
    insp_dev_provider = _FakeProvider()
    insp_dev_provider.add_lead("9000001", {"email": insp_dev_email,
                                           "custom_variables": per_lead_vars(insp_dev_review,
                                                                             insp_dev_sv)})
    insp_dev_attio = _FakeAttio(people=[])
    insp_dev_ids_by_name = {"dev-e2e/sales/magnet": "9000001"}
    real_read_overlay_insp = read_dev_overlay_entry
    globals()["read_dev_overlay_entry"] = lambda e, **k: (
        insp_dev_entry if e == insp_dev_email else None)
    try:
        buf_insp_dev = io.StringIO()
        with _ctx.redirect_stdout(buf_insp_dev):
            _inspect_lead(insp_dev_provider, insp_dev_attio, insp_dev_email,
                          insp_dev_ids_by_name, env="dev")
        out_insp_dev = buf_insp_dev.getvalue()
        check("_inspect_lead --env dev (verifier 2b): resolves an e2e seed from the dev "
              "overlay and reads back all 4 fields equal, never the false 'differs' an "
              "Attio-only lookup would print for a seed with no Attio person",
              (out_insp_dev.count(" equal"), out_insp_dev.count(" differs")), (4, 0))
    finally:
        globals()["read_dev_overlay_entry"] = real_read_overlay_insp

    # ---- per_lead_vars / render-test, with and without a fake sales_send
    review = "Campaign: sales/Leasing/L4/C-suite/11-250/magnet\nPair: H1 x 24\nVerifier: pass\n\n" \
            "Subject: leasing at Atrium\n\nHi Bob,\n\nhook line. magnet line.\n\nBest,\nLuka"
    sv = {"email_2": "Bob, one more thing.", "email_3": "Last note."}
    parsed = parse_review_email_fallback(review)
    check("parse_review_email_fallback: subject and body split correctly",
          parsed, ("leasing at Atrium", "Hi Bob,\n\nhook line. magnet line.\n\nBest,\nLuka"))
    cv_fallback = per_lead_vars(review, sv)
    check("per_lead_vars (no sales_send importable): subject_1/email_1 from review_email, "
          "email_2/email_3 from send_vars",
          cv_fallback, {"subject_1": "leasing at Atrium",
                       "email_1": "Hi Bob,\n\nhook line. magnet line.\n\nBest,\nLuka",
                       "email_2": "Bob, one more thing.", "email_3": "Last note."})
    fake_mod = _fake_sales_send_module()
    sys.modules["tools.ingest.sales_send"] = fake_mod
    try:
        cv_injected = per_lead_vars(review, sv)
        check("per_lead_vars: once sales_send is importable (injected fake), delegates to it",
              cv_injected, cv_fallback)
    finally:
        del sys.modules["tools.ingest.sales_send"]
    check("render-test refuses a non-e2e address", canary.is_e2e("bob@acmepm.com"), False)
    check("render-test accepts an e2e address", canary.is_e2e("bob+e2e-d1-001@naironapp.com"), True)
    payload = build_render_test_payload(
        to_addr="bob+e2e-d1-001@naironapp.com", first_name="E2E", last_name="Render",
        company_name="Acme PM", review_email_text=review, send_vars=sv)
    check("build_render_test_payload: email/first/last swapped, company kept, 4 custom vars",
          (payload["email"], payload["first_name"], payload["company_name"],
           set(payload["custom_variables"])),
          ("bob+e2e-d1-001@naironapp.com", "E2E", "Acme PM", set(REQUIRED_VARS)))

    # ---- cmd_render_test --apply: per_lead_hold, the frozen Attio-person refusal
    # (F26.4's mutation-check target), --force-mismatch timing, the dev overlay
    # write, and --no-activate/unpush-check, all through monkeypatched factories
    # (never a real Attio/Smartlead/S3 call).
    real_attio_client, real_provider, real_campaign_ids, real_overlay = (
        _attio_client, _provider, _campaign_ids, write_dev_overlay_entry)

    def _rt_run(person, *, campaign="magnet", allow_draft=False, no_activate=False,
               force_mismatch=False, to="bob+e2e-d1-001@naironapp.com",
               extra_people=(), cid="9000001"):
        fake_provider = _FakeProvider()
        fake_attio = _FakeAttio(people=[person, *extra_people])
        overlay_calls = []
        globals()["_attio_client"] = lambda **k: fake_attio
        globals()["_provider"] = lambda env, **k: fake_provider
        globals()["_campaign_ids"] = lambda env: {_RENDER_TEST_CAMPAIGNS[campaign]: cid}
        globals()["write_dev_overlay_entry"] = lambda entry, **k: overlay_calls.append(entry)
        try:
            buf = io.StringIO()
            with _ctx.redirect_stdout(buf), _ctx.redirect_stderr(buf):
                rc = cmd_render_test(argparse.Namespace(
                    person="p1", fixture=None, to=to, campaign=campaign,
                    allow_draft=allow_draft, no_activate=no_activate,
                    force_mismatch=force_mismatch, apply=True))
            return rc, buf.getvalue(), fake_provider, overlay_calls
        finally:
            globals()["_attio_client"], globals()["_provider"] = real_attio_client, real_provider
            globals()["_campaign_ids"] = real_campaign_ids
            globals()["write_dev_overlay_entry"] = real_overlay

    approved_sv = {"_campaign": "sales/Leasing/L4/C-suite/11-250/magnet",
                  "_hook_id": "H1", "_magnet_id": "24", "_config_version": "v1",
                  "email_2": "Bob, one more thing.", "email_3": "Last note."}
    approved_review = "Subject: leasing at Atrium\n\nHi Bob,\n\nhook line. magnet line.\n\nBest,\nLuka"
    approved_person = _fixture_person("p1", "bob@acmepm.com", send_vars=approved_sv,
                                      review_email=approved_review, hook_status="approved")

    rc, out, fp, overlay_calls = _rt_run(approved_person)
    check("render-test --apply: an approved per-lead person pushes clean, "
          "the frozen all-equal line byte for byte (CONTEXT.md §3.14 'readback')",
          (rc, "keys 4 · subject equal · email_1 equal · email_2 equal · email_3 equal "
               "· _keys none" in out),
          (0, True))
    check("render-test --apply: writes exactly one dev overlay entry, by email, "
          "with the enrollment's hook_id/magnet_id/config_version",
          (len(overlay_calls), overlay_calls[0]["email"], overlay_calls[0]["enrollment"]["hook_id"],
           overlay_calls[0]["enrollment"]["magnet_id"]),
          (1, "bob+e2e-d1-001@naironapp.com", "H1", "24"))
    check("render-test --apply: a magnet-campaign push activates the dev campaign "
          "(it started DRAFT)",
          fp.campaign("9000001").status, "active")

    draft_person = _fixture_person("p1", "bob@acmepm.com", send_vars=approved_sv,
                                   review_email=approved_review, hook_status="draft")
    rc_draft, out_draft, _, _ = _rt_run(draft_person, allow_draft=False)
    check("render-test --apply: a draft (unapproved) pick refuses without --allow-draft",
          (rc_draft, "REFUSED" in out_draft), (2, True))
    rc_allowed, out_allowed, _, _ = _rt_run(draft_person, allow_draft=True)
    check("render-test --apply: --allow-draft lets a review_pending (draft) pick through",
          rc_allowed, 0)
    rejected_person = _fixture_person("p1", "bob@acmepm.com", send_vars=approved_sv,
                                      review_email=approved_review, hook_status="rejected")
    rc_rejected, out_rejected, _, _ = _rt_run(rejected_person, allow_draft=True)
    check("render-test --apply: --allow-draft never lets a REJECTED pick through "
          "(only review_pending is 'draft')",
          rc_rejected, 2)

    # End-to-end proof of the e2e-address guard (sales_campaigns.py ~675),
    # run through cmd_render_test itself rather than probing canary.is_e2e
    # in isolation: a mutation that disables the guard (`if False and not
    # canary.is_e2e(final_addr):`) must fail this check, not just the
    # standalone is_e2e assertion above.
    rc_real, out_real, fp_real, _ = _rt_run(approved_person, to="someone.real@gmail.com")
    check("render-test --apply: end to end, refuses a non-e2e FINAL address "
          "(the guard at ~line 675) and never calls add_lead for it",
          (rc_real,
           "REFUSED: someone.real@gmail.com is not an e2e address "
           "(needs the +e2e-<slug> shape)" in out_real,
           "someone.real@gmail.com" in fp_real._leads),
          (2, True, False))

    # The mutation-check target (F26.4): the exact frozen refusal string,
    # ellipsis character included, the record id included. A mutation that
    # drops the (<rid>) or swaps the ellipsis for three dots must make this
    # fail.
    existing = _fixture_person("existing-1", "bob+e2e-d1-001@naironapp.com")
    rc_attio, out_attio, _, _ = _rt_run(approved_person, extra_people=[existing])
    check("render-test --apply: REFUSED, byte for byte, when the final address is "
          "already an Attio person (F26.4 mutation-check target)",
          (rc_attio,
           "REFUSED: bob+e2e-d1-001@naironapp.com is an Attio person (existing-1): "
           "use a +e2e-d1-… seed" in out_attio),
          (2, True))

    rc_fm, out_fm, fp_fm, overlay_calls_fm = _rt_run(approved_person, force_mismatch=True,
                                                     campaign="readback-check")
    check("render-test --force-mismatch: the push itself still lands the CORRECT "
          "email_1 (only email_2 is corrupted, and only AFTER the push)",
          fp_fm._leads["bob+e2e-d1-001@naironapp.com"]["custom_fields"].get("email_1"),
          html_field(approved_review.split("\n\n", 1)[1]))
    check("render-test --force-mismatch: the printed read-back line catches exactly "
          "the corrupted field (email_2 'differs'), the others still 'equal' (never "
          "Python's True/False, and never the frozen all-equal line)",
          ("email_2 differs" in out_fm, "subject equal" in out_fm,
           "email_1 equal" in out_fm, "email_3 equal" in out_fm,
           "keys 4 · subject equal · email_1 equal · email_2 equal · email_3 equal "
           "· _keys none" in out_fm),
          (True, True, True, True, False))
    check("render-test --force-mismatch: proves the live per-push pause path "
          "(CONTEXT.md §3.14 'Per-push read-back and pause'): PER-LEAD paused 1, "
          "the lead's own status PAUSED, and the overlay enrollment outcome set Paused",
          (rc_fm, "PER-LEAD paused 1" in out_fm,
           "bob+e2e-d1-001@naironapp.com: status PAUSED" in out_fm,
           fp_fm._leads["bob+e2e-d1-001@naironapp.com"]["status"],
           overlay_calls_fm[0]["enrollment"]["outcome"]),
          (0, True, True, "PAUSED", "Paused"))

    rc_na, out_na, fp_na, _ = _rt_run(approved_person, no_activate=True)
    check("render-test --no-activate: pushes and reads back, but leaves the "
          "campaign exactly as it found it",
          fp_na.campaign("9000001").status, "draft")
    rc_uc, out_uc, fp_uc, _ = _rt_run(approved_person, campaign="unpush-check")
    check("render-test: unpush-check never activates, even without --no-activate "
          "(CONTEXT.md §3.11: it stays DRAFTED on purpose)",
          fp_uc.campaign("9000001").status, "draft")

    # ---- set-magnet (F13.12): the pure guard, the pure rewrites, then
    # cmd_set_magnet end to end through monkeypatched factories (never a
    # real Attio/Smartlead/S3 call), covering the two F26.4 mutation-check
    # targets: an unknown magnet id is refused, and a magnet already sent
    # to this person is refused.
    check("set_magnet_refusal: an unknown magnet id is refused (F26.4 mutation-check target)",
          set_magnet_refusal(magnet_id="999", magnet_known=False, already_sent=False),
          "REFUSED: magnet '999' is unknown to the outreach copy config")
    check("set_magnet_refusal: a magnet already sent to this person is refused "
          "(F26.4 mutation-check target)",
          set_magnet_refusal(magnet_id="91", magnet_known=True, already_sent=True),
          "REFUSED: magnet '91' was already sent to this person")
    check("set_magnet_refusal: known and never sent to this person clears to rewrite",
          set_magnet_refusal(magnet_id="91", magnet_known=True, already_sent=False), None)

    pair_review = ("Campaign: sales/Leasing/L2/Manager/11-250/magnet\nPair: H1x90\n"
                   "Verifier: approved\n\nSubject: leasing calls\n\nHi Alex,\n\nbody.\n\nBest,\nLuka")
    check("rewrite_pair_line: rewrites ONLY the Pair: line, Campaign/Verifier/Subject/body untouched",
          rewrite_pair_line(pair_review, "H2x91"),
          pair_review.replace("Pair: H1x90", "Pair: H2x91"))
    check("pair_line_of: reads the current Pair: value", pair_line_of(pair_review), "H1x90")
    check("rewrite_pair_line: a text with no Pair: line at all is returned unchanged",
          rewrite_pair_line("Subject: x\n\nbody", "H2x91"), "Subject: x\n\nbody")

    from .outreach_copy import Magnet as _OCMagnet
    magnet_91 = _OCMagnet(id="91", name="Free listing help", approach="sales", status="live",
                         what_they_get="", copy="", email_2="Hi {{first_name}}, checking back.",
                         email_3="Last note for {{company}}.", reply_context="",
                         levels=("L1", "L2", "L3", "L4"), criteria={}, criteria_text="",
                         placeholders=("first_name", "company"))
    base_sv = {"_campaign": "sales/Leasing/L2/Manager/11-250/magnet", "_hook_id": "H1",
              "_magnet_id": "90", "_config_version": "v8", "_batch": "b1",
              "subject_1": "leasing calls", "email_1": "Hi Alex,\n\nbody.\n\nBest,\nLuka",
              "email_2": "old email 2", "email_3": "old email 3"}
    new_sv_fallback, unfilled_fallback = rewrite_send_vars_for_magnet(
        base_sv, magnet=magnet_91, hook_id="H1", config_version="v9",
        values={"first_name": "Alex", "company": "Atrium"})
    check("rewrite_send_vars_for_magnet (no sales_send importable, local fallback): "
          "_magnet_id/_config_version swapped, email_2/email_3 refilled from the NEW magnet",
          (new_sv_fallback["_magnet_id"], new_sv_fallback["_config_version"],
           new_sv_fallback["email_2"], new_sv_fallback["email_3"], unfilled_fallback),
          ("91", "v9", "Hi Alex, checking back.", "Last note for Atrium.", []))
    check("rewrite_send_vars_for_magnet: subject_1/email_1/_batch/_campaign pinned "
         "unchanged (CONTEXT.md §3.14 'Never touches the Subject or the body ... keeps _batch')",
          (new_sv_fallback["subject_1"], new_sv_fallback["email_1"],
           new_sv_fallback["_batch"], new_sv_fallback["_campaign"]),
          (base_sv["subject_1"], base_sv["email_1"], base_sv["_batch"], base_sv["_campaign"]))
    check("rewrite_send_vars_for_magnet: _hook_id follows the explicit new hook when one is given",
          rewrite_send_vars_for_magnet(base_sv, magnet=magnet_91, hook_id="H2", config_version="v9",
                                       values={})[0]["_hook_id"],
          "H2")
    fake_mod_sm = _fake_sales_send_module()
    # Captured BEFORE `sys.modules["tools.ingest.sales_send"]` is swapped
    # below, so this closure still reaches the REAL `_fill`/`_FIRST`/`_ALL`
    # rather than the fake module's (which has no reason to carry every
    # private helper the real one does).
    from .sales_send import _fill as _real_fill, _FIRST as _real_FIRST, _ALL as _real_ALL

    def _sm_build_send_vars(*, campaign_name, hook_id, magnet_id, config_version, batch,
                            subject_1, email_1, email_2_template, email_3_template, values):
        e2, u1 = _real_fill(email_2_template, values, _real_ALL)
        e3, u2 = _real_fill(email_3_template, values, _real_ALL)
        return ({"_campaign": campaign_name, "_hook_id": hook_id, "_magnet_id": magnet_id,
                "_config_version": config_version, "_batch": batch,
                "subject_1": subject_1, "email_1": email_1, "email_2": e2, "email_3": e3},
               list(dict.fromkeys(u1 + u2)))
    fake_mod_sm.build_send_vars = _sm_build_send_vars
    sys.modules["tools.ingest.sales_send"] = fake_mod_sm
    try:
        new_sv_real, unfilled_real = rewrite_send_vars_for_magnet(
            base_sv, magnet=magnet_91, hook_id="H1", config_version="v9",
            values={"first_name": "Alex", "company": "Atrium"})
        check("rewrite_send_vars_for_magnet: once sales_send is importable (injected fake), "
             "delegates to its own build_send_vars and gets the same fill",
              (new_sv_real["email_2"], new_sv_real["email_3"]), (new_sv_fallback["email_2"],
                                                                 new_sv_fallback["email_3"]))
    finally:
        del sys.modules["tools.ingest.sales_send"]

    class _FakeHookSM:
        def __init__(self, hid, name):
            self.id, self.name = hid, name

    class _FakeOutreachCopyConfig:
        def __init__(self, magnets, version="v9"):
            self._magnets, self.version = magnets, version
            self._hooks = {"H1": _FakeHookSM("H1", "Slow listing"),
                           "H2": _FakeHookSM("H2", "Who I am")}

        def magnet(self, mid):
            return self._magnets.get(mid)

        def hook(self, hid):
            return self._hooks.get(hid)

    sm_person = _fixture_person("p-sm", "alex@atrium.example", send_vars=base_sv,
                                review_email=pair_review,
                                job_title="Leasing Manager", target_level="L2",
                                hook_status="approved", first_name="Alex", last_name="Render",
                                company_id="co-sm")
    sm_company = {"id": {"record_id": "co-sm"}, "values": {"name": [{"value": "Atrium"}]}}
    sm_pair_91 = "H1 Slow listing x 91 Free listing help"

    class _BrokenMergeAttio(_FakeAttio):
        """merge raises for one object, or silently drops every write (the
        old bug: a dry client under --apply)."""
        fail_object = None
        drop_object = None
        drop_all = False
        drop_field = None  # one attribute silently dropped from every write
        # (n, exc): the n-th campaign_enrollments query (1-based) raises exc.
        # Query 1 is the already-sent read, query 2 the dispatch-state read.
        query_error = None
        _enr_queries = 0

        def query(self, object_name, filter=None, limit=None):
            if object_name == "campaign_enrollments" and self.query_error is not None:
                self._enr_queries += 1
                if self._enr_queries == self.query_error[0]:
                    raise self.query_error[1]
            return super().query(object_name, filter, limit=limit)

        def merge(self, object_name, record_id, values):
            if self.drop_all or object_name == self.drop_object:
                return None
            if object_name == self.fail_object:
                raise RuntimeError("attio 500")
            if self.drop_field:
                values = {k: v for k, v in values.items() if k != self.drop_field}
            return super().merge(object_name, record_id, values)

    def _sm_run(person, *, magnet_id="91", hook=None, apply=False, cfg_magnets=None,
                enrollments=(), extra_people=(), fake_provider_sm=None, companies=(sm_company,),
                thread_state=None, magnet_needed=None, fail_object=None, drop_all=False,
                drop_list_sync=False, drop_object=None, drop_field=None, drop_s3_put=False,
                campaign_ids=None, campaign_ids_error=None, query_error=None):
        # Deep copies: a run's merges must never leak into the shared
        # fixtures the next run starts from.
        fake_attio_sm = _BrokenMergeAttio(
            people=json.loads(json.dumps([person, *extra_people])),
            enrollments=json.loads(json.dumps(list(enrollments))),
            companies=json.loads(json.dumps(list(companies))))
        fake_attio_sm.fail_object, fake_attio_sm.drop_all = fail_object, drop_all
        fake_attio_sm.drop_object, fake_attio_sm.drop_field = drop_object, drop_field
        fake_attio_sm.query_error = query_error
        fake_cfg = _FakeOutreachCopyConfig(cfg_magnets if cfg_magnets is not None
                                           else {"91": magnet_91})
        fake_provider_sm = fake_provider_sm if fake_provider_sm is not None else _FakeProvider()
        store = {"threads": dict(thread_state or {}), "list": dict(magnet_needed or {}),
                 "attio_apply": [], "s3_puts": 0}

        def _attio_factory(*, apply):
            store["attio_apply"].append(apply)
            return fake_attio_sm

        def _s3_get(bucket, key):
            return json.loads(json.dumps(store["threads"].get(key))) if key in store["threads"] else None

        def _s3_put(bucket, key, value):
            store["s3_puts"] += 1
            if not drop_s3_put:  # drop_s3_put: S3 answers OK but the object never changes
                store["threads"][key] = json.loads(json.dumps(value))

        def _list_entry(attio, pid):
            e = store["list"].get(pid)
            return dict(e, person_id=pid) if e is not None else None

        def _list_sync(attio, pid, values):
            if not drop_list_sync:
                store["list"][pid] = {**store["list"].get(pid, {}), **values}
        ids_sm = (dict(campaign_ids) if campaign_ids is not None
                  else {"sales/Leasing/L2/Manager/11-250/magnet": "9000002"})

        def _ids_strict(env):
            if campaign_ids_error is not None:  # the Campaigns tab read itself failed
                raise campaign_ids_error
            return dict(ids_sm)
        real_sm = (_attio_client, _load_outreach_copy_config, _provider, _campaign_ids,
                   _s3_get_json, _s3_put_json, _magnet_needed_entry, _magnet_needed_sync,
                   _campaign_ids_strict)
        globals()["_attio_client"] = _attio_factory
        globals()["_load_outreach_copy_config"] = lambda: fake_cfg
        globals()["_provider"] = lambda env, **k: fake_provider_sm
        globals()["_campaign_ids_strict"] = _ids_strict
        # The lenient reader answers what the tab holds, {} on a failed
        # read: set-magnet must never decide "already dispatched" off it.
        globals()["_campaign_ids"] = lambda env: ({} if campaign_ids_error is not None
                                                  else dict(ids_sm))
        globals()["_s3_get_json"], globals()["_s3_put_json"] = _s3_get, _s3_put
        globals()["_magnet_needed_entry"] = _list_entry
        globals()["_magnet_needed_sync"] = _list_sync
        try:
            buf = io.StringIO()
            with _ctx.redirect_stdout(buf), _ctx.redirect_stderr(buf):
                try:
                    rc = cmd_set_magnet(argparse.Namespace(
                        person="p-sm", magnet=magnet_id, hook=hook, apply=apply))
                except Exception as e:  # a disabled guard must fail its NAMED check, not crash
                    rc = f"crash: {type(e).__name__}"
            return rc, buf.getvalue(), fake_attio_sm, store
        finally:
            (globals()["_attio_client"], globals()["_load_outreach_copy_config"],
             globals()["_provider"], globals()["_campaign_ids"], globals()["_s3_get_json"],
             globals()["_s3_put_json"], globals()["_magnet_needed_entry"],
             globals()["_magnet_needed_sync"], globals()["_campaign_ids_strict"]) = real_sm

    rc_unk, out_unk, att_unk, _ = _sm_run(sm_person, magnet_id="999", apply=True)
    check("cmd_set_magnet: refuses an unknown magnet id before writing anything "
         "(F26.4 mutation-check target)",
          (rc_unk, "REFUSED" in out_unk, "unknown" in out_unk, att_unk.merges), (2, True, True, []))
    already_sent_enrollment = _fixture_enrollment(
        "e-sm-1", "p-sm", smartlead_campaign_id="9000002", outcome="Active")
    already_sent_enrollment["values"]["magnet_id"] = [{"value": "91"}]
    rc_sent, out_sent, att_sent, _ = _sm_run(sm_person, magnet_id="91", apply=True,
                                             enrollments=[already_sent_enrollment])
    check("cmd_set_magnet: refuses a magnet already sent to this person (F26.4 mutation-check "
         "target)", (rc_sent, "REFUSED" in out_sent, "already sent" in out_sent, att_sent.merges),
          (2, True, True, []))
    rc_dry, out_dry, fake_attio_dry, st_dry = _sm_run(sm_person, magnet_id="91", apply=False)
    check("cmd_set_magnet dry: a DRY Attio client, exits 0, writes nothing (no merge recorded)",
          (rc_dry, st_dry["attio_apply"], fake_attio_dry.merges), (0, [False], []))
    check("cmd_set_magnet dry: prints the _magnet_id/email_2/email_3/Pair before -> after "
         "(the frozen pair_label text) and leaves hook_status unchanged (F26.4 mutation-check "
         "target)",
          ("_magnet_id: '90' -> '91'" in out_dry, f"Pair: 'H1x90' -> '{sm_pair_91}'" in out_dry,
           "hook_status: 'approved' (unchanged)" in out_dry),
          (True, True, True))
    rc_ap, out_ap, fake_attio_ap, st_ap = _sm_run(sm_person, magnet_id="91", apply=True)
    check("cmd_set_magnet --apply: a LIVE Attio client writes send_vars/review_email once, "
          "never touches hook_status, and reads back clean (exit 0)",
          (rc_ap, st_ap["attio_apply"], len(fake_attio_ap.merges), fake_attio_ap.merges[0][0],
           "hook_status" in fake_attio_ap.merges[0][2], "FAILED" in out_ap),
          (0, [True], 1, "people", False, False))
    merged_sv = json.loads(fake_attio_ap.merges[0][2]["send_vars"])
    check("cmd_set_magnet --apply: the written send_vars really carries the new magnet/hook/config",
          (merged_sv["_magnet_id"], merged_sv["_hook_id"], merged_sv["_config_version"]),
          ("91", "H1", "v9"))
    check("cmd_set_magnet --apply: the written review_email's Pair line is the frozen "
          "pair_label text for the new pair",
          pair_line_of(fake_attio_ap.merges[0][2]["review_email"]), sm_pair_91)
    merged_sv_hook = json.loads(_sm_run(sm_person, magnet_id="91", hook="H2", apply=True)[2]
                                .merges[0][2]["send_vars"])
    check("cmd_set_magnet --apply --hook: the explicit new hook id lands in send_vars",
          merged_sv_hook["_hook_id"], "H2")
    rc_drop, out_drop, _, _ = _sm_run(sm_person, magnet_id="91", apply=True, drop_all=True)
    check("cmd_set_magnet --apply: a person write that never lands (a dry client, or Attio "
          "dropping it) fails the read-back and exits non-zero",
          (rc_drop, "FAILED: send_vars _magnet_id read back '90'" in out_drop), (1, True))
    rc_rdrop, out_rdrop, _, _ = _sm_run(sm_person, magnet_id="91", apply=True,
                                        drop_field="review_email")
    check("cmd_set_magnet --apply: send_vars lands but the review_email write is dropped -> "
          "the review_email read-back is FAILED and exits non-zero (send_vars all read back "
          "equal, so only that read-back can catch it)",
          (rc_rdrop, f"FAILED: review_email read back Pair 'H1x90', want '{sm_pair_91}'"
           in out_rdrop, "FAILED: send_vars" in out_rdrop),
          (1, True, False))

    magnet_no_fill = _OCMagnet(id="92", name="No company fill", approach="sales", status="live",
                              what_they_get="", copy="", email_2="Hi {{first_name}}.",
                              email_3="Last note for {{listing_name}}.", reply_context="",
                              levels=("L1", "L2", "L3", "L4"), criteria={}, criteria_text="",
                              placeholders=("first_name", "listing_name"))
    rc_unfilled, out_unfilled, fake_attio_unfilled, _ = _sm_run(
        sm_person, magnet_id="92", apply=True, cfg_magnets={"92": magnet_no_fill})
    check("cmd_set_magnet --apply: REFUSES rather than writing when a token set-magnet never "
         "fills ({{listing_name}}) is left in email_2/email_3 (F13.12, F26.4 mutation-check "
         "target; the dry run already warned, --apply used to write it anyway)",
          (rc_unfilled, "REFUSED" in out_unfilled, fake_attio_unfilled.merges),
          (2, True, []))

    # ---- set-magnet "After dispatch" (F13.12): a lead already PUSHED into
    # THIS magnet campaign (an Active enrollment) but not yet SENT a step.
    # Every write is read back; any failed write exits non-zero.
    class _FakeMagnetForThread:
        id, name = "91", "Free listing help"
    pushed_enrollment = _fixture_enrollment("e-sm-pushed", "p-sm",
                                            smartlead_campaign_id="9000002", outcome="Active")
    pushed_enrollment["values"]["magnet_id"] = [{"value": "90"}]
    sm_key = _thread_state_key("alex@atrium.example")
    sm_threads = {sm_key: {"magnet_ref": {"hook_id": "H1", "magnet_id": "90"},
                           "magnet": {"id": "90", "name": "Old magnet", "hook_id": "H1",
                                      "hook_name": "Slow listing", "status": "needed"}}}
    sm_list = {"p-sm": {"magnet": "90 · Old magnet", "hook": "H1 · Slow listing"}}
    rc_pushed, out_pushed, fake_attio_pushed, st_pushed = _sm_run(
        sm_person, magnet_id="91", hook="H2", apply=True, enrollments=[pushed_enrollment],
        thread_state=sm_threads, magnet_needed=sm_list)
    check("cmd_set_magnet --apply, After dispatch: enrollment, thread state and Magnet needed "
          "all updated and read back, exit 0 (F13.12, F26.4 mutation-check target)",
          (rc_pushed, "enrollment e-sm-pushed read back: magnet_id '91'" in out_pushed,
           "Smartlead's email_2/email_3 still hold the OLD text" in out_pushed,
           "FAILED" in out_pushed),
          (0, True, True, False))
    check("cmd_set_magnet --apply, After dispatch: the thread magnet record carries the new "
          "id/name/hook_id/hook_name and magnet_ref is cleared",
          ("magnet_ref" in st_pushed["threads"][sm_key],
           {k: st_pushed["threads"][sm_key]["magnet"][k] for k in ("id", "name", "hook_id",
                                                                   "hook_name")}),
          (False, {"id": "91", "name": "Free listing help", "hook_id": "H2",
                   "hook_name": "Who I am"}))
    check("cmd_set_magnet --apply, After dispatch: the Magnet needed entry holds "
          "'<id> · <name>' for both magnet and hook (magnet_list.entry_values' format)",
          {k: st_pushed["list"]["p-sm"][k] for k in ("magnet", "hook")},
          {"magnet": "91 · Free listing help", "hook": "H2 · Who I am"})
    rc_enrfail, out_enrfail, _, _ = _sm_run(
        sm_person, magnet_id="91", apply=True, enrollments=[pushed_enrollment],
        thread_state=sm_threads, magnet_needed=sm_list, fail_object="campaign_enrollments")
    check("cmd_set_magnet --apply, After dispatch: a failed enrollment write is FAILED and "
          "exits non-zero (the reply agent reads the enrollment ids first)",
          (rc_enrfail, "FAILED: enrollment update failed" in out_enrfail), (1, True))
    rc_edrop, out_edrop, _, _ = _sm_run(
        sm_person, magnet_id="91", apply=True, enrollments=[pushed_enrollment],
        thread_state=sm_threads, magnet_needed=sm_list, drop_object="campaign_enrollments")
    check("cmd_set_magnet --apply, After dispatch: an enrollment write that silently does not "
          "land fails the enrollment read-back, exit non-zero",
          (rc_edrop, "FAILED: enrollment e-sm-pushed read back" in out_edrop), (1, True))
    rc_s3drop, out_s3drop, _, st_s3drop = _sm_run(
        sm_person, magnet_id="91", apply=True, enrollments=[pushed_enrollment],
        thread_state=sm_threads, magnet_needed=sm_list, drop_s3_put=True)
    check("cmd_set_magnet --apply, After dispatch: an S3 thread put that answers OK but never "
          "lands leaves magnet_ref cached -> the thread read-back is FAILED, exit non-zero",
          (rc_s3drop, st_s3drop["s3_puts"],
           "FAILED: thread state read back still holds magnet_ref" in out_s3drop),
          (1, 1, True))
    sm_threads_rec_only = {sm_key: {"magnet": dict(sm_threads[sm_key]["magnet"])}}
    rc_s3rec, out_s3rec, _, _ = _sm_run(
        sm_person, magnet_id="91", hook="H2", apply=True, enrollments=[pushed_enrollment],
        thread_state=sm_threads_rec_only, magnet_needed=sm_list, drop_s3_put=True)
    check("cmd_set_magnet --apply, After dispatch: a dropped S3 put on a thread with only a "
          "magnet record (no magnet_ref) fails the magnet-record read-back, exit non-zero",
          (rc_s3rec, "FAILED: thread magnet record read back '90'/'H1', want '91'/'H2'"
           in out_s3rec), (1, True))
    rc_lfail, out_lfail, _, _ = _sm_run(
        sm_person, magnet_id="91", apply=True, enrollments=[pushed_enrollment],
        thread_state=sm_threads, magnet_needed=sm_list, drop_list_sync=True)
    check("cmd_set_magnet --apply, After dispatch: a Magnet needed write that does not read "
          "back is FAILED, exit non-zero",
          (rc_lfail, "FAILED: Magnet needed entry read back" in out_lfail), (1, True))
    rc_pdry, out_pdry, att_pdry, st_pdry = _sm_run(
        sm_person, magnet_id="91", apply=False, enrollments=[pushed_enrollment],
        thread_state=sm_threads, magnet_needed=sm_list)
    check("cmd_set_magnet dry, After dispatch: prints what it would update, writes nothing "
          "(no Attio merge, no S3 put)",
          (rc_pdry, "would update the enrollment" in out_pdry, att_pdry.merges,
           st_pdry["s3_puts"]),
          (0, True, [], 0))
    legacy_provider = _FakeProvider()
    legacy_provider.add_lead("4086413", {"email": "alex@atrium.example", "custom_variables": {}})
    rc_leg, out_leg, _, _ = _sm_run(sm_person, magnet_id="91", apply=True,
                                    fake_provider_sm=legacy_provider)
    check("cmd_set_magnet: a person who is a Smartlead lead only in a LEGACY campaign is not "
          "'already dispatched' (never a global GET /leads/?email=)",
          (rc_leg, "Smartlead's email_2/email_3 still hold" in out_leg), (0, False))

    # ---- set-magnet FAILS CLOSED when a read that decides "already
    # dispatched?" fails (verifier W5-w2b MEDIUM): an unreadable Campaigns
    # tab used to read as {} -> "never pushed" -> rc 0 with the enrollment,
    # thread magnet_ref and Magnet needed entry all left on the old magnet.
    sheet_down = CampaignIdsUnreadable("SheetError: gsheets get failed: invalid_grant")
    for apply_flag in (True, False):
        rc_tab, out_tab, att_tab, st_tab = _sm_run(
            sm_person, magnet_id="91", hook="H2", apply=apply_flag,
            enrollments=[pushed_enrollment], thread_state=sm_threads, magnet_needed=sm_list,
            campaign_ids_error=sheet_down)
        mode = "--apply" if apply_flag else "dry"
        check(f"cmd_set_magnet {mode}: a Campaigns tab that cannot be read on a PUSHED lead is "
              f"REFUSED (exit 2) naming the cause, before any write: no person/enrollment merge, "
              f"no S3 put, thread magnet_ref and Magnet needed entry untouched (F26.4 "
              f"mutation-check target)",
              (rc_tab, "REFUSED: cannot tell whether p-sm is already dispatched: the Campaigns "
                       "tab could not be read (SheetError: gsheets get failed: invalid_grant)"
               in out_tab, att_tab.merges, st_tab["s3_puts"],
               st_tab["threads"][sm_key].get("magnet_ref"), st_tab["list"]["p-sm"]["magnet"],
               "would rewrite" in out_tab or "rewriting" in out_tab),
              (2, True, [], 0, {"hook_id": "H1", "magnet_id": "90"}, "90 · Old magnet", False))
    rc_noid, out_noid, att_noid, _ = _sm_run(
        sm_person, magnet_id="91", apply=True, enrollments=[pushed_enrollment],
        thread_state=sm_threads, magnet_needed=sm_list, campaign_ids={})
    check("cmd_set_magnet --apply: a Campaigns tab that reads fine but holds no smartlead_id for "
          "the person's _campaign is REFUSED (exit 2), never read as 'not dispatched'",
          (rc_noid, "has no smartlead_id on the Campaigns tab" in out_noid, att_noid.merges),
          (2, True, []))
    rc_eq, out_eq, att_eq, _ = _sm_run(
        sm_person, magnet_id="91", apply=True, enrollments=[pushed_enrollment],
        thread_state=sm_threads, magnet_needed=sm_list,
        query_error=(2, RuntimeError("attio 503")))
    check("cmd_set_magnet --apply: a failed enrollment read (the dispatch-state query) is "
          "REFUSED (exit 2) naming the cause, nothing written",
          (rc_eq, "the Attio enrollments could not be read (RuntimeError: attio 503)" in out_eq,
           att_eq.merges), (2, True, []))
    rc_sq, out_sq, att_sq, _ = _sm_run(
        sm_person, magnet_id="91", apply=True, enrollments=[pushed_enrollment],
        query_error=(1, RuntimeError("attio 503")))
    check("cmd_set_magnet --apply: a failed already-sent read is REFUSED (exit 2) naming the "
          "cause, nothing written",
          (rc_sq, "the magnets already sent to p-sm could not be read (RuntimeError: attio 503)"
           in out_sq, att_sq.merges), (2, True, []))
    keyless_provider = _FakeProvider()
    keyless_provider.api_key = ""
    keyless_provider.add_lead("9000002", {"email": "alex@atrium.example", "custom_variables": {}})
    rc_nokey, out_nokey, att_nokey, _ = _sm_run(sm_person, magnet_id="91", apply=True,
                                                fake_provider_sm=keyless_provider)
    check("cmd_set_magnet --apply: no enrollment and no Smartlead key (campaigns_holding would "
          "answer {}) is REFUSED (exit 2), never read as 'not in Smartlead'",
          (rc_nokey, "no Smartlead API key" in out_nokey, att_nokey.merges), (2, True, []))

    class _LookupDownProvider(_FakeProvider):
        def campaigns_holding(self, emails):
            raise RuntimeError("smartlead 502")
    rc_sl, out_sl, att_sl, _ = _sm_run(sm_person, magnet_id="91", apply=True,
                                       fake_provider_sm=_LookupDownProvider())
    check("cmd_set_magnet --apply: a failed Smartlead lead lookup is REFUSED (exit 2) naming "
          "the cause, nothing written",
          (rc_sl, "the Smartlead lead lookup failed (RuntimeError: smartlead 502)" in out_sl,
           att_sl.merges), (2, True, []))

    # The strict reader itself: a failed sheet read, an empty tab or a
    # missing header RAISES (naming the cause); the lenient wrapper other
    # readers use still answers {}. `_sheet_client` is the selftest's
    # raising offline seam here, so the first case is a genuine failed read.
    def _strict_error(fn, env="prod"):
        try:
            fn(env)
        except CampaignIdsUnreadable as e:
            return str(e)
        return None
    check("_campaign_ids_strict: a failed Campaigns tab read RAISES CampaignIdsUnreadable "
          "naming the cause (never {})",
          "RuntimeError: sales_campaigns selftest is offline: _sheet_client was not faked"
          == _strict_error(_campaign_ids_strict), True)
    check("_campaign_ids (lenient, for readers that fail closed on missing ids themselves): "
          "the same failed read is {}",
          _SELFTEST_REAL.get("_campaign_ids", _campaign_ids)("prod"), {})

    class _GridClient:
        def __init__(self, grid):
            self.grid = grid

        def get(self, rng):
            return self.grid
    real_sheet_client_sm = _sheet_client
    try:
        for label, grid, want in (
                ("an empty tab", [], "the Campaigns tab read back empty"),
                ("a tab with no smartlead_id header", [["name", "status"], ["x", "Live"]],
                 "the Campaigns tab has no name/smartlead_id header")):
            globals()["_sheet_client"] = lambda args, _g=grid: _GridClient(_g)
            check(f"_campaign_ids_strict: {label} RAISES naming the cause",
                  _strict_error(_campaign_ids_strict), want)
        globals()["_sheet_client"] = lambda args: _GridClient(
            [["name", "smartlead_id"], ["sales/Leasing/L2/Manager/11-250/magnet", "9000002"],
             ["no-id-yet", ""]])
        check("_campaign_ids_strict: a readable tab maps name -> id, a row with no id is absent",
              _campaign_ids_strict("prod"), {"sales/Leasing/L2/Manager/11-250/magnet": "9000002"})
    finally:
        globals()["_sheet_client"] = real_sheet_client_sm
    real_s3_get, real_s3_put = _s3_get_json, _s3_put_json
    thread_store: dict[str, dict] = {}

    def _fake_s3_get(bucket, key):
        return thread_store.get(key)

    def _fake_s3_put(bucket, key, value):
        thread_store[key] = json.loads(json.dumps(value))

    # ---- _update_thread_for_magnet_change (F13.12 "After dispatch": "clears the S3 thread
    # magnet_ref cache, updates any thread magnet record" -- CONTEXT.md §3.14; previously
    # untested and, separately, keyed on REPLY_STATE_PREFIX, an env var a bare local run
    # never exports, so every real lookup silently missed).
    thread_store.clear()
    globals()["_s3_get_json"], globals()["_s3_put_json"] = _fake_s3_get, _fake_s3_put
    try:
        key = _thread_state_key("alex@atrium.example")
        check("_thread_state_key: the real reply_agent.ReplyAgent.thread_key shape, prefixed "
             "'prod/' (set-magnet is prod-only; REPLY_STATE_PREFIX is a Lambda-only env var "
             "a bare local run never exports)",
              key, "prod/reply-threads/alex%40atrium.example.json")
        thread_store[key] = {"magnet_ref": {"hook_id": "H1", "magnet_id": "90"},
                             "magnet": {"id": "90", "name": "Old magnet", "hook_id": "H1",
                                       "status": "needed"}}
        lines = _update_thread_for_magnet_change("alex@atrium.example",
                                                 magnet=_FakeMagnetForThread(), hook_id="H1",
                                                 apply=True)
        check("_update_thread_for_magnet_change --apply: clears magnet_ref AND rewrites the "
             "thread's magnet record to the new magnet (both named in CONTEXT.md §3.14, "
             "neither implemented before)",
              ("magnet_ref" in thread_store[key], thread_store[key]["magnet"]["id"],
               thread_store[key]["magnet"]["name"], thread_store[key]["magnet"]["status"]),
              (False, "91", "Free listing help", "needed"))
        check("_update_thread_for_magnet_change: reports both steps, never silently",
              (any("cleared" in l for l in lines), any("updated the thread's magnet record" in l
                                                       for l in lines)),
              (True, True))
        thread_store.clear()
        lines_none = _update_thread_for_magnet_change("nobody@x.com",
                                                       magnet=_FakeMagnetForThread(),
                                                       hook_id="H1", apply=True)
        check("_update_thread_for_magnet_change: no thread state at all -> both 'nothing to "
             "do' lines, never a crash", len(lines_none), 2)
        thread_store[key] = {"magnet": {"id": "90", "name": "Old", "status": "needed"}}
        lines_dry = _update_thread_for_magnet_change("alex@atrium.example",
                                                      magnet=_FakeMagnetForThread(), hook_id="",
                                                      apply=False)
        check("_update_thread_for_magnet_change dry: reports the change but writes nothing",
              (thread_store[key]["magnet"]["id"], any("would update" in l for l in lines_dry)),
              ("90", True))
    finally:
        globals()["_s3_get_json"], globals()["_s3_put_json"] = real_s3_get, real_s3_put

    # ---- tools/ingest/fixtures/sales_render.json (render-test --fixture,
    # F15.11's dev readback-check leg): loaded here directly rather than
    # only ever by a live `render-test --fixture` run, so a change to the
    # file is caught the moment --selftest runs, not the next time someone
    # happens to invoke render-test by hand.
    from .attio import Attio
    fixture_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "fixtures", "sales_render.json")
    fx_person, fx_company, fx_review_email, fx_send_vars = _render_test_source(
        argparse.Namespace(fixture=fixture_path, person=None), attio=None)
    check("fixtures/sales_render.json: 4 custom keys, embedded (review_email/send_vars on "
         "the person record) and top-level copies equal",
          (set(fx_send_vars) >= {"email_1", "email_2", "email_3", "subject_1"},
           Attio.value(fx_person, "review_email"), fx_review_email,
           json.loads(Attio.value(fx_person, "send_vars")), fx_send_vars),
          (True, fx_review_email, fx_review_email, fx_send_vars, fx_send_vars))
    from . import dispatch as _dispatch_mod_fx
    fx_first_name, _ = _dispatch_mod_fx._names(fx_person)
    check("fixtures/sales_render.json: the body greets the fixture person BY their own "
         "first name (was 'Hi Alex' for a person named 'Fixture Render')",
          all(f"Hi {fx_first_name}," in fx_send_vars[k] for k in ("email_1", "email_2", "email_3")),
          True)
    from . import sales_send as _real_sales_send_fx
    fx_hold = _real_sales_send_fx.per_lead_hold(
        fx_person, fx_send_vars, fx_send_vars["_campaign"],
        sent_magnets=frozenset(), batch=fx_send_vars["_batch"],
        rendered_ids={Attio.record_id(fx_person)})
    check("fixtures/sales_render.json: per_lead_hold -> None (a fully-approved draft with no "
         "remaining {{ }} tokens, exactly what render-test --fixture needs to proceed)",
          fx_hold, None)

    # ---- readback
    fake_provider = _FakeProvider()
    expected = {"subject_1": "leasing at Atrium", "email_1": "Hi Bob,\n\nhook. magnet.\n\nBest,\nLuka",
               "email_2": "Bob, one more thing.", "email_3": "Last note."}
    fake_provider.add_lead("9000001", {"email": "bob@acmepm.com", "custom_variables": dict(expected)})
    actual_cf = fake_provider._leads["bob@acmepm.com"]["custom_fields"]
    eq = fields_equal(expected, actual_cf)
    check("fields_equal: subject_1 compared raw, email_1/2/3 compared via html_field",
          eq, {"subject_1": True, "email_1": True, "email_2": True, "email_3": True})
    row = ReadbackRow(email="bob@acmepm.com", campaign="sales/Leasing/L4/C-suite/11-250/magnet",
                      paused_field=None, fields_equal=eq, luka_edit=False)
    rline = format_readback_line(row)
    check("format_readback_line: the frozen all-equal line, byte for byte "
          "(CONTEXT.md §3.14 'readback': criteria grep this exact substring)",
          rline,
          "bob@acmepm.com · sales/Leasing/L4/C-suite/11-250/magnet · keys 4 · "
          "subject equal · email_1 equal · email_2 equal · email_3 equal · "
          "_keys none · luka_edit: no")
    check("readback_all_equal: one clean row, zero bad counts -> True",
          readback_all_equal([row], not_pushed=0, unpushed=0, enrolled_not_in_smartlead=0,
                             in_smartlead_not_in_report=0),
          True)
    check("readback_all_equal: no rows at all -> False (never vacuously true)",
          readback_all_equal([], not_pushed=0, unpushed=0, enrolled_not_in_smartlead=0,
                             in_smartlead_not_in_report=0),
          False)
    mismatched = dict(actual_cf)
    mismatched["email_2"] = "something else entirely"
    bad_row = ReadbackRow(email="bob@acmepm.com", campaign="x",
                          paused_field=None, fields_equal=fields_equal(expected, mismatched),
                          luka_edit=False)
    check("readback_all_equal: one mismatched field -> False",
          readback_all_equal([bad_row], not_pushed=0, unpushed=0, enrolled_not_in_smartlead=0,
                             in_smartlead_not_in_report=0),
          False)
    check("format_readback_line: a mismatch names the differing field ('email_2 differs'), "
          "never Python's True/False, and never the frozen all-equal line",
          ("email_2 differs" in format_readback_line(bad_row),
           "email_2 equal True" not in format_readback_line(bad_row),
           "subject equal · email_1 equal · email_2 equal · email_3 equal · _keys none"
           in format_readback_line(bad_row)),
          (True, True, False))
    paused_row = ReadbackRow(email="x@y.com", campaign="z", paused_field="email_2",
                             fields_equal={}, luka_edit=False)
    check("format_readback_line: a paused row prints 'paused · <field>', never the 4 equal tokens",
          format_readback_line(paused_row), "x@y.com · z · paused · email_2")
    check("readback_all_equal: a non-zero paused count blocks all-equal on its own",
          readback_all_equal([row], not_pushed=0, unpushed=0, enrolled_not_in_smartlead=0,
                             in_smartlead_not_in_report=0, paused=1),
          False)
    check("readback_all_equal: any paused row -> False",
          readback_all_equal([paused_row], not_pushed=0, unpushed=0, enrolled_not_in_smartlead=0,
                             in_smartlead_not_in_report=0),
          False)
    # F15.15 case 1 (verifier MEDIUM): `unpushed` is information only, per
    # prd-full ("not pushed and unpushed are information only") — the
    # OPPOSITE of the old pinned rule here. A nonzero `unpushed` must
    # never block `activate` on its own.
    check("readback_all_equal: a nonzero 'unpushed' count does NOT block all-equal "
          "(F15.15 case 1: unpushed is information only, never a gate)",
          readback_all_equal([row], not_pushed=0, unpushed=1, enrolled_not_in_smartlead=0,
                             in_smartlead_not_in_report=0),
          True)
    check("readback_all_equal: enrolled_not_in_smartlead/in_smartlead_not_in_report "
          "still gate, unlike unpushed",
          (readback_all_equal([row], not_pushed=0, unpushed=0, enrolled_not_in_smartlead=1,
                              in_smartlead_not_in_report=0),
           readback_all_equal([row], not_pushed=0, unpushed=0, enrolled_not_in_smartlead=0,
                              in_smartlead_not_in_report=1)),
          (False, False))
    # verifier MEDIUM: "keys 4" and "_keys none" were hard-coded and never
    # checked. A lead holding exactly the 4 required fields equal, but
    # with a stray extra key (an underscore key included), must NOT read
    # as all-equal: the frozen line's own claims ("keys 4", "_keys none")
    # would otherwise be printed false.
    extra_key_row = ReadbackRow(email="bob@acmepm.com", campaign="x", paused_field=None,
                                fields_equal=eq, luka_edit=False,
                                key_count=5, underscore_keys=("_hook_id",))
    check("ReadbackRow.row_all_equal: a stray extra ('_hook_id') key fails even "
          "though all 4 required fields read back equal",
          extra_key_row.row_all_equal, False)
    five_plain_keys_row = ReadbackRow(email="bob@acmepm.com", campaign="x", paused_field=None,
                                      fields_equal=eq, luka_edit=False,
                                      key_count=5, underscore_keys=())
    check("ReadbackRow.row_all_equal: 5 keys with NO underscore key still fails (the key_count "
          "clause on its own, not only the _ keys one)",
          five_plain_keys_row.row_all_equal, False)
    check("format_readback_line: the stray-key row names the real count and the "
          "underscore key, never the frozen 'keys 4 · … · _keys none' line",
          (("keys 5" in format_readback_line(extra_key_row)),
           ("_keys _hook_id" in format_readback_line(extra_key_row))),
          (True, True))
    check("readback_all_equal: a stray-key row -> False even though every required "
          "field is equal",
          readback_all_equal([extra_key_row], not_pushed=0, unpushed=0,
                             enrolled_not_in_smartlead=0, in_smartlead_not_in_report=0),
          False)

    # ---- detect_luka_edit (pure)
    base_sv = {"subject_1": "leasing at Atrium",
              "email_1": "Hi Bob,\n\nhook line. magnet line.\n\nBest,\nLuka"}
    check("detect_luka_edit: stored review_email matches send_vars's own render -> no edit",
          detect_luka_edit(review, base_sv), False)
    edited_review = "Subject: leasing at Atrium (edited)\n\nHi Bob,\n\nhook line. magnet line.\n\nBest,\nLuka"
    check("detect_luka_edit: a changed Subject -> edit detected",
          detect_luka_edit(edited_review, base_sv), True)
    check("detect_luka_edit: trailing whitespace/CRLF differences never count as an edit",
          detect_luka_edit(review.replace("\n", "\r\n") + "   ", base_sv), False)
    check("detect_luka_edit: send_vars with neither key at all (nothing rendered yet) "
          "reads as no edit, never a guess",
          detect_luka_edit(review, {}), False)

    # ---- _readback_batch / _readback_one_email: expected comes from Attio's send_vars
    # + review_email (CONTEXT.md §3.14 "readback"), never from the frozen per_lead.sends
    # shape alone (which carries no email_1/2/3 at all) and never from send_vars alone.
    real_runs_dir, real_attio_client4, real_provider4 = _runs_dir, _attio_client, _provider
    import tempfile as _tf
    with _tf.TemporaryDirectory() as tmp_runs2:
        rb_report = {"applied": True, "batch": "b1", "started": "2026-10-27T00:00:00",
                    "report": {"per_lead": {"sends": [
                        {"record_id": "p9", "email": "carol@acmepm.com",
                         "campaign_id": "9000001",
                         "campaign": "sales/Leasing/L4/C-suite/11-250/magnet",
                         "hook_id": "H1", "magnet_id": "24", "config_version": "v1",
                         "subject_1": "leasing at Atrium"}]}}}
        with open(os.path.join(tmp_runs2, "2026-10-27-b1-dispatch.json"), "w") as f:
            json.dump(rb_report, f)
        rb_sv = {"_campaign": "sales/Leasing/L4/C-suite/11-250/magnet", "_hook_id": "H1",
                "_magnet_id": "24", "_config_version": "v1", "subject_1": "leasing at Atrium",
                "email_1": "Hi Carol,\n\nhook. magnet.\n\nBest,\nLuka", "email_2": "e2", "email_3": "e3"}
        rb_review = "Subject: leasing at Atrium\n\nHi Carol,\n\nhook. magnet.\n\nBest,\nLuka"
        rb_person = _fixture_person("p9", "carol@acmepm.com", send_vars=rb_sv, review_email=rb_review)
        rb_provider = _FakeProvider()
        rb_provider.add_lead("9000001", {"email": "carol@acmepm.com", "custom_variables": {
            "subject_1": rb_sv["subject_1"], "email_1": rb_sv["email_1"],
            "email_2": rb_sv["email_2"], "email_3": rb_sv["email_3"]}})
        rb_attio = _FakeAttio(people=[rb_person])
        globals()["_runs_dir"] = lambda: tmp_runs2
        globals()["_attio_client"] = lambda **k: rb_attio
        globals()["_provider"] = lambda env, **k: rb_provider
        try:
            buf = io.StringIO()
            with _ctx.redirect_stdout(buf):
                rc_rb = _readback_batch(argparse.Namespace(batch="b1", env="prod"))
            out_rb = buf.getvalue()
            check("_readback_batch: a correctly pushed lead reads all 4 fields equal "
                  "(the old bug forced email_1/2/3 to False, since the report's own "
                  "per_lead.sends shape has no body fields at all), the frozen line",
                  (rc_rb,
                   "keys 4 · subject equal · email_1 equal · email_2 equal · email_3 "
                   "equal · _keys none" in out_rb,
                   "all equal" in out_rb and "NOT all equal" not in out_rb),
                  (0, True, True))

            rb_person2 = _fixture_person(
                "p9", "carol@acmepm.com",
                send_vars=rb_sv, review_email="Subject: edited subject\n\nHi Carol,\n\nhook. magnet.\n\nBest,\nLuka")
            rb_attio.people = [rb_person2]
            buf2 = io.StringIO()
            with _ctx.redirect_stdout(buf2):
                _readback_batch(argparse.Namespace(batch="b1", env="prod"))
            check("_readback_batch: luka_edit: yes when the stored review_email no longer "
                  "matches send_vars's own render",
                  "luka_edit: yes" in buf2.getvalue(), True)
        finally:
            globals()["_runs_dir"] = real_runs_dir
            globals()["_attio_client"], globals()["_provider"] = real_attio_client4, real_provider4

    # ---- verifier repro R10: an unpushed lead (Attio enrollment outcome
    # -> Never sent) must read as "unpushed (Never sent): 1", never a
    # false "paused · not_found", and must NOT block "all equal" (F15.15
    # case 1; the OLD bug printed "unpushed (Never sent): 0 · paused: 1 ·
    # NOT all equal").
    with _tf.TemporaryDirectory() as tmp_runs3:
        up_report = {"applied": True, "batch": "b2", "started": "2026-10-27T00:00:00",
                    "report": {"per_lead": {"sends": [
                        {"record_id": "p9", "email": "carol@acmepm.com",
                         "campaign_id": "9000001",
                         "campaign": "sales/Leasing/L4/C-suite/11-250/magnet",
                         "hook_id": "H1", "magnet_id": "24", "config_version": "v1",
                         "subject_1": "leasing at Atrium"},
                        {"record_id": "p11", "email": "dave@acmepm.com",
                         "campaign_id": "9000001",
                         "campaign": "sales/Leasing/L4/C-suite/11-250/magnet",
                         "hook_id": "H1", "magnet_id": "24", "config_version": "v1",
                         "subject_1": "leasing at Atrium"}]}}}
        with open(os.path.join(tmp_runs3, "2026-10-27-b2-dispatch.json"), "w") as f:
            json.dump(up_report, f)
        up_person = _fixture_person("p9", "carol@acmepm.com", send_vars=rb_sv, review_email=rb_review)
        up_person2 = _fixture_person("p11", "dave@acmepm.com", send_vars=rb_sv, review_email=rb_review)
        up_enrollment = _fixture_enrollment("enr-dave", "p11", smartlead_campaign_id="9000001",
                                            outcome=account_state.NEVER_SENT_OUTCOME)
        up_provider = _FakeProvider()
        up_provider.add_lead("9000001", {"email": "carol@acmepm.com", "custom_variables": {
            "subject_1": rb_sv["subject_1"], "email_1": rb_sv["email_1"],
            "email_2": rb_sv["email_2"], "email_3": rb_sv["email_3"]}})
        # dave is NOT added: `unpush` (no --fix) already deleted him.
        up_attio = _FakeAttio(people=[up_person, up_person2], enrollments=[up_enrollment])
        globals()["_runs_dir"] = lambda: tmp_runs3
        globals()["_attio_client"] = lambda **k: up_attio
        globals()["_provider"] = lambda env, **k: up_provider
        try:
            buf_up = io.StringIO()
            with _ctx.redirect_stdout(buf_up):
                rc_up = _readback_batch(argparse.Namespace(batch="b2", env="prod"))
            out_up = buf_up.getvalue()
            check("_readback_batch (R10): an unpushed lead prints 'unpushed (Never "
                  "sent)', never 'paused · not_found', and the batch's trailing "
                  "counts read unpushed 1 / paused 0",
                  (rc_up, "dave@acmepm.com · sales/Leasing/L4/C-suite/11-250/magnet · "
                   "unpushed (Never sent)" in out_up,
                   "dave@acmepm.com · sales/Leasing/L4/C-suite/11-250/magnet · paused "
                   "· not_found" in out_up,
                   "unpushed (Never sent): 1" in out_up, "paused: 0" in out_up,
                   "all equal" in out_up and "NOT all equal" not in out_up),
                  (0, True, False, True, True, True))
        finally:
            globals()["_runs_dir"] = real_runs_dir
            globals()["_attio_client"], globals()["_provider"] = real_attio_client4, real_provider4

    one_sv = {"_campaign": "sales/Leasing/L4/C-suite/11-250/magnet",
             "email_1": "Hi Dana,\n\nhook. magnet.\n\nBest,\nLuka", "email_2": "e2", "email_3": "e3"}
    one_review = "Subject: leasing at Atrium\n\nHi Dana,\n\nhook. magnet.\n\nBest,\nLuka"
    one_person = _fixture_person("p10", "dana@acmepm.com", send_vars=one_sv, review_email=one_review)
    one_provider = _FakeProvider()
    one_provider.add_lead("9000001", {"email": "dana@acmepm.com", "custom_variables": {
        "subject_1": "leasing at Atrium", "email_1": one_sv["email_1"],
        "email_2": "e2", "email_3": "e3"}})
    one_attio = _FakeAttio(people=[one_person])
    real_attio_client5, real_provider5, real_campaign_ids5 = _attio_client, _provider, _campaign_ids
    globals()["_attio_client"] = lambda **k: one_attio
    globals()["_provider"] = lambda env, **k: one_provider
    globals()["_campaign_ids"] = lambda env: {one_sv["_campaign"]: "9000001"}
    try:
        buf3 = io.StringIO()
        with _ctx.redirect_stdout(buf3):
            _readback_one_email(argparse.Namespace(email="dana@acmepm.com", env="prod"))
        check("_readback_one_email: expected is per_lead_vars(review_email, send_vars), "
              "never send_vars alone (which has no subject_1 key here at all)",
              "subject equal" in buf3.getvalue() and "email_1 equal" in buf3.getvalue(),
              True)
    finally:
        globals()["_attio_client"], globals()["_provider"] = real_attio_client5, real_provider5
        globals()["_campaign_ids"] = real_campaign_ids5

    # ---- _readback_one_email --env dev (verifier finding 2a, F15.9/F15.15):
    # an e2e seed has no Attio person at all, so `readback --email <seed>
    # --env dev` must resolve send_vars/review_email from the dev overlay
    # `render-test --apply` wrote, never print "not an Attio person", and
    # produce the same frozen all-equal line the real `--lead`/Attio path
    # does.
    rb_dev_email = "bob+e2e-d1-003@naironapp.com"
    rb_dev_sv = {"_hook_id": "H1", "_magnet_id": "24", "_config_version": "v1",
                "email_2": "dev e2", "email_3": "dev e3"}
    rb_dev_review = "Subject: dev subj\n\ndev body line."
    rb_dev_entry = {"email": rb_dev_email, "send_vars": rb_dev_sv, "review_email": rb_dev_review,
                   "enrollment": {"campaign_name": "dev-e2e/sales/magnet",
                                 "smartlead_campaign_id": "9000001"}}
    rb_dev_provider = _FakeProvider()
    rb_dev_provider.add_lead("9000001", {"email": rb_dev_email,
                                         "custom_variables": per_lead_vars(rb_dev_review, rb_dev_sv)})
    real_provider_rb, real_read_overlay_rb = _provider, read_dev_overlay_entry
    globals()["_provider"] = lambda env, **k: rb_dev_provider
    globals()["read_dev_overlay_entry"] = lambda e, **k: (rb_dev_entry if e == rb_dev_email else None)
    try:
        buf_rb_dev = io.StringIO()
        with _ctx.redirect_stdout(buf_rb_dev):
            rc_rb_dev = _readback_one_email(argparse.Namespace(email=rb_dev_email, env="dev"))
        out_rb_dev = buf_rb_dev.getvalue()
        check("_readback_one_email --env dev (verifier 2a): resolves an e2e seed from "
              "the dev overlay, never Attio ('not an Attio person' is never printed), "
              "and the frozen all-equal line reads keys 4, all 4 fields equal",
              (rc_rb_dev, "not an Attio person" in out_rb_dev,
               "keys 4 · subject equal · email_1 equal · email_2 equal · email_3 equal "
               "· _keys none" in out_rb_dev),
              (0, False, True))
        buf_rb_miss = io.StringIO()
        with _ctx.redirect_stdout(buf_rb_miss):
            rc_rb_miss = _readback_one_email(argparse.Namespace(
                email="nobody+e2e-d1-x@naironapp.com", env="dev"))
        out_rb_miss = buf_rb_miss.getvalue()
        check("_readback_one_email --env dev: no overlay entry for this seed is a plain "
              "'no dev overlay entry' exit 1, never the Attio-flavoured 'not an Attio "
              "person' message",
              (rc_rb_miss, "no dev overlay entry" in out_rb_miss,
               "not an Attio person" in out_rb_miss),
              (1, True, False))
    finally:
        globals()["_provider"], globals()["read_dev_overlay_entry"] = (
            real_provider_rb, real_read_overlay_rb)

    # ---- activate_guard
    check("activate_guard: unknown campaign refuses, byte for byte, the live "
          "negative test's exact message",
          activate_guard(name="x", campaign_id="999999999", campaign_exists=False, is_magnet_name=True,
                         lead_count=1, readback_all_equal_by_batch={"b1": True},
                         has_approved_magnet_dispatch=True),
          (False, "REFUSED: campaign 999999999 not found"))
    check("activate_guard: a non-magnet name refuses",
          activate_guard(name="x", campaign_id="cid-1", campaign_exists=True, is_magnet_name=False,
                         lead_count=1, readback_all_equal_by_batch={"b1": True},
                         has_approved_magnet_dispatch=True)[0],
          False)
    check("activate_guard: READBACK not all equal refuses",
          activate_guard(name="x", campaign_id="cid-1", campaign_exists=True, is_magnet_name=True,
                         lead_count=1, readback_all_equal_by_batch={"b1": False},
                         has_approved_magnet_dispatch=True)[0],
          False)
    check("activate_guard: before any approved magnet dispatch refuses",
          activate_guard(name="x", campaign_id="cid-1", campaign_exists=True, is_magnet_name=True,
                         lead_count=1, readback_all_equal_by_batch={"b1": True},
                         has_approved_magnet_dispatch=False)[0],
          False)
    ok0, msg0 = activate_guard(name="sales/Leasing/L4/C-suite/11-250/magnet", campaign_id="cid-1",
                              campaign_exists=True, is_magnet_name=True,
                              lead_count=0, readback_all_equal_by_batch={"b1": True},
                              has_approved_magnet_dispatch=True)
    check("activate_guard: a 0-lead campaign is SKIPPED, not refused, with the frozen "
          "'skipped <name>: 0 leads ...' string (the name is IN the message)",
          (ok0, msg0), (True, "skipped sales/Leasing/L4/C-suite/11-250/magnet: 0 leads "
                              "(Smartlead refuses an empty start)"))
    check("activate_guard: a 0-lead campaign is skipped even with NO approved magnet "
          "dispatch at all, proving the 0-lead skip is checked BEFORE the proof "
          "(a 0-lead campaign could never have received a per-lead send yet)",
          activate_guard(name="x", campaign_id="cid-1", campaign_exists=True, is_magnet_name=True,
                         lead_count=0, readback_all_equal_by_batch={"b1": True},
                         has_approved_magnet_dispatch=False)[0],
          True)
    ok1, msg1 = activate_guard(name="x", campaign_id="cid-1", campaign_exists=True, is_magnet_name=True,
                              lead_count=5, readback_all_equal_by_batch={"b1": True},
                              has_approved_magnet_dispatch=True)
    check("activate_guard: everything clean -> ok", (ok1, msg1), (True, "ok"))
    check("activate_guard: no batch named at all is refused (READBACK must have run for at "
          "least one batch; never a vacuous all-equal)",
          activate_guard(name="x", campaign_id="cid-1", campaign_exists=True, is_magnet_name=True,
                         lead_count=5, readback_all_equal_by_batch={},
                         has_approved_magnet_dispatch=True),
          (False, "REFUSED: no batch named; pass --batch"))

    # ---- _lead_count (LIVE BUG #3, 2026-10-28, PROBE-0): GET
    # /campaigns/{id} carries no `lead_count` key on the real Smartlead
    # response; the real count comes from the campaign's own leads
    # listing, one cheap GET /campaigns/{id}/leads?offset=0&limit=1 ->
    # `total_leads`.
    lc_provider = _FakeProvider()
    lc_campaign = lc_provider.campaign("9000001")  # its raw carries no lead_count key at all
    check("_lead_count: c is None short-circuits to 0, no network call made",
          (_lead_count(lc_provider, None), lc_provider.calls), (0, []))
    lc_provider._lead_totals["9000001"] = 3
    check("_lead_count: GET /campaigns/{id} has no lead_count key; the leads listing's "
          "total_leads 3 is read instead",
          _lead_count(lc_provider, lc_campaign), 3)
    check("_lead_count: the one call is the cheap offset=0&limit=1 leads listing, not a "
          "second raw campaign fetch",
          ("GET", "/campaigns/9000001/leads", {"offset": 0, "limit": 1}, None) in lc_provider.calls,
          True)
    lc_provider._lead_totals["9000001"] = 0
    check("_lead_count: total_leads 0 -> 0 (a truly empty campaign; the 0-lead skip, not a "
          "refusal)",
          _lead_count(lc_provider, lc_campaign), 0)

    class _RaisingLeadsProvider(_FakeProvider):
        """`_FakeProvider`, except the one-call leads-listing probe RAISES
        (a 5xx, a timeout after retries — whatever `_request` surfaces as
        `SmartleadError`), so the fail-closed path is proven against a
        raise, not just a 0 answer."""
        def _request(self, method, path, params=None, body=None):
            if method == "GET" and path.endswith("/leads") and "message-history" not in path:
                raise SmartleadError("smartlead GET .../campaigns/9000001/leads -> 500: boom")
            return super()._request(method, path, params=params, body=body)

    lc_raising = _RaisingLeadsProvider()
    check("_lead_count: the leads-listing call raising fails CLOSED (0, never a crash, never "
          "treated as non-empty)",
          _lead_count(lc_raising, lc_raising.campaign("9000001")), 0)

    # ---- _has_approved_magnet_dispatch: any-of-4, hermetic (its own tmp runs dir, never
    # the real tools/ingest/runs/)
    import tempfile
    with tempfile.TemporaryDirectory() as tmp_runs:
        # The real shape (dispatch.py's finalize step): `batch` sits
        # under the nested `report` key, never at the top level.
        report = {"applied": True, "started": "2026-10-27T00:00:00",
                 "report": {"batch": "b1", "per_lead": {"sends": [{"campaign_id": "cid-L2"}]}}}
        with open(os.path.join(tmp_runs, "2026-10-27-b1-dispatch.json"), "w") as f:
            json.dump(report, f)
        check("a send into cid-L2 (not cid-L4, the id this check is nominally 'for') still "
              "counts, since the proof is checked across all 4 magnet ids together",
              _has_approved_magnet_dispatch({"cid-L4", "cid-L2", "cid-L1", "cid-L3"},
                                            created_at={"cid-L4": "2026-10-01", "cid-L2": "2026-10-01",
                                                       "cid-L1": "2026-10-01", "cid-L3": "2026-10-01"},
                                            runs_dir=tmp_runs),
              True)
        check("the same report proves nothing for a set of ids it never sent into",
              _has_approved_magnet_dispatch({"cid-L4", "cid-L1", "cid-L3"},
                                            created_at={"cid-L4": "2026-10-01", "cid-L1": "2026-10-01",
                                                       "cid-L3": "2026-10-01"},
                                            runs_dir=tmp_runs),
              False)
    with tempfile.TemporaryDirectory() as tmp_e2e:
        e2e_report = {"applied": True, "started": "2026-10-27T00:00:00",
                     "report": {"batch": "e2e-s1-canary",
                               "per_lead": {"sends": [{"campaign_id": "cid-L2"}]}}}
        with open(os.path.join(tmp_e2e, "2026-10-27-e2e-s1-canary-dispatch.json"), "w") as f:
            json.dump(e2e_report, f)
        check("an e2e- batch never counts as proof, whatever it sent into",
              _has_approved_magnet_dispatch({"cid-L2"}, created_at={"cid-L2": "2026-10-01"},
                                            runs_dir=tmp_e2e),
              False)
    with tempfile.TemporaryDirectory() as tmp_unapplied:
        with open(os.path.join(tmp_unapplied, "2026-10-27-b1-dispatch.json"), "w") as f:
            json.dump({"applied": False, "started": "2026-10-27T00:00:00",
                       "report": {"batch": "b1",
                                  "per_lead": {"sends": [{"campaign_id": "cid-L2"}]}}}, f)
        check("_has_approved_magnet_dispatch: an applied:false report never counts, whatever "
              "its sends list (F26.4 mutation-check target)",
              _has_approved_magnet_dispatch({"cid-L2"}, created_at={"cid-L2": "2026-10-01"},
                                            runs_dir=tmp_unapplied),
              False)
    with tempfile.TemporaryDirectory() as tmp_before:
        with open(os.path.join(tmp_before, "2026-09-27-b0-dispatch.json"), "w") as f:
            json.dump({"applied": True, "started": "2026-09-27T00:00:00Z",
                       "report": {"batch": "b0",
                                  "per_lead": {"sends": [{"campaign_id": "cid-L2"}]}}}, f)
        check("_has_approved_magnet_dispatch: a report that started BEFORE the campaign's "
              "created_at never counts (F26.4 mutation-check target)",
              _has_approved_magnet_dispatch({"cid-L2"},
                                            created_at={"cid-L2": "2026-10-01T00:00:00Z"},
                                            runs_dir=tmp_before),
              False)

    # ---- cmd_activate end to end (D7, the one-way door): the real command
    # with module fakes (provider, campaign ids, READBACK, a tmp runs dir),
    # so every guard between dry and live fails a NAMED check when it is
    # switched off: READBACK, the --campaign-id name check, the
    # after-approval proof, the --apply gate and the provider's dry flag.
    import dataclasses as _dc_act
    act_l4 = PROD_CAMPAIGN_NAMES[0]
    act_legacy = "sales/Leasing/L2/Manager/11-250/slow-listing"
    act_ids = {name: ("9000001" if name == act_l4 else f"900001{i}")
               for i, name in enumerate(PROD_CAMPAIGN_NAMES)}
    act_ids[act_legacy] = "4091651"
    # The proof: one applied, non-e2e dispatch that sent into the L4 magnet
    # id after its created_at (2026-10-26). It also sent into the legacy id,
    # so a broken name check would have real proof to activate it with.
    act_proof = {"applied": True, "started": "2026-10-27T09:00:00Z",
                 "report": {"batch": "b9", "per_lead": {"sends": [
                     {"campaign_id": "9000001"}, {"campaign_id": "4091651"}]}}}

    def _act_provider():
        prov = _FakeProvider()
        base = prov._campaigns["9000001"]
        for name, cid in act_ids.items():
            if name in PROD_CAMPAIGN_NAMES and cid != "9000001":
                prov._campaigns[cid] = _dc_act.replace(
                    base, id=cid, name=name,
                    raw={"created_at": "2026-10-26T00:00:00Z"})
        prov._campaigns["4091651"] = _dc_act.replace(
            base, id="4091651", name=act_legacy, status="paused",
            raw={"created_at": "2026-09-01T00:00:00Z"})
        # Lead counts come from the leads-listing probe now (LIVE BUG #3),
        # never `raw['lead_count']` — the real Smartlead campaign GET has
        # no such key. Only the L4 magnet id holds a lead; the legacy id's
        # 5 proves activate's own magnet-name check, not its lead count,
        # is what keeps it out (it is never looped over by name).
        prov._lead_totals = {cid: 0 for cid in act_ids.values()}
        prov._lead_totals["9000001"] = 1
        prov._lead_totals["4091651"] = 5
        prov.activated = []
        real_activate_fn = prov.activate

        def _activate_rec(cid):
            prov.activated.append(str(cid))
            real_activate_fn(cid)
        prov.activate = _activate_rec
        return prov

    def _act_provider_raising(missing_cid):
        """F14.4 live negative (DS4 step 5): `_act_provider()`, except
        `campaign(missing_cid)` RAISES the exact live `SmartleadError`
        Smartlead sent (404, `Campaign not found - Invalid campaign_id.`)
        instead of the `_FakeProvider` default of quietly returning
        `None`. Proves `cmd_activate`'s OWN guard (`_campaign_or_not_
        found`) catches this, not just that `_FakeProvider.campaign`
        happens to be forgiving."""
        prov = _act_provider()
        real_campaign = prov.campaign

        def _campaign(cid):
            if str(cid) == str(missing_cid):
                raise SmartleadError(
                    f"smartlead GET https://server.smartlead.ai/api/v1/campaigns/"
                    f"REDACTED -> 404: "
                    '{"error":"Campaign not found - Invalid campaign_id."}')
            return real_campaign(cid)
        prov.campaign = _campaign
        return prov

    def _act_run(*, apply, readback_rc=0, proof=True, campaign_id=None, batches=("b9",),
                 provider_factory=_act_provider):
        prov = provider_factory()
        calls = {"provider_apply": [], "readback": []}

        def _prov_factory(env, *, apply):
            calls["provider_apply"].append((env, apply))
            return prov

        def _fake_readback(ns):
            calls["readback"].append((ns.batch, ns.env))
            return readback_rc
        real_act = (_provider, _campaign_ids, cmd_readback, _runs_dir)
        buf_act = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp_act:
            if proof:
                with open(os.path.join(tmp_act, "2026-10-27-b9-dispatch.json"), "w") as f:
                    json.dump(act_proof, f)
            globals()["_provider"] = _prov_factory
            globals()["_campaign_ids"] = lambda env: dict(act_ids)
            globals()["cmd_readback"] = _fake_readback
            globals()["_runs_dir"] = lambda: tmp_act
            try:
                with _ctx.redirect_stdout(buf_act), _ctx.redirect_stderr(buf_act):
                    try:
                        rc_act = cmd_activate(argparse.Namespace(
                            env="prod", batch=list(batches), apply=apply,
                            campaign_id=campaign_id))
                    except Exception as e:  # a disabled guard fails its NAMED check
                        rc_act = f"crash: {type(e).__name__}: {e}"
            finally:
                (globals()["_provider"], globals()["_campaign_ids"], globals()["cmd_readback"],
                 globals()["_runs_dir"]) = real_act
        return rc_act, buf_act.getvalue(), prov, calls

    rc_a, out_a, prov_a, calls_a = _act_run(apply=True)
    check("cmd_activate --apply: READBACK all equal + an approved magnet dispatch -> starts the "
          "L4 magnet campaign through a LIVE provider, skips the 3 with 0 leads, exit 0",
          (rc_a, f"activating {act_l4} (9000001)" in out_a, prov_a.activated,
           prov_a.campaign("9000001").status, calls_a["provider_apply"], calls_a["readback"],
           out_a.count("0 leads (Smartlead refuses an empty start)")),
          (0, True, ["9000001"], "active", [("prod", True)], [("b9", "prod")], 3))
    rc_b, out_b, prov_b, _ = _act_run(apply=True, readback_rc=1)
    check("cmd_activate --apply: a READBACK that is not all equal is REFUSED and nothing is "
          "started (F26.4 mutation-check target)",
          (rc_b, f"{act_l4}: REFUSED: READBACK not all equal for batch(es) b9" in out_b,
           prov_b.activated, prov_b.campaign("9000001").status, "activating" in out_b),
          (2, True, [], "draft", False))
    rc_c, out_c, prov_c, calls_c = _act_run(apply=False)
    check("cmd_activate dry: prints 'would activate', builds a DRY provider and starts nothing "
          "(F26.4 mutation-check target)",
          (rc_c, f"would activate {act_l4} (9000001)" in out_c, prov_c.activated,
           prov_c.campaign("9000001").status, calls_c["provider_apply"]),
          (0, True, [], "draft", [("prod", False)]))
    rc_d, out_d, prov_d, calls_d = _act_run(apply=True, campaign_id="4091651")
    check("cmd_activate --campaign-id <a live, non-magnet campaign>: REFUSED before any "
          "READBACK, nothing started, even with a dispatch that sent into it (F26.4 "
          "mutation-check target)",
          (rc_d, "REFUSED: not one of the 4 magnet campaign names" in out_d, prov_d.activated,
           prov_d.campaign("4091651").status, calls_d["readback"]),
          (2, True, [], "paused", []))
    rc_e, out_e, prov_e, _ = _act_run(apply=True, campaign_id="999999999")
    check("cmd_activate --campaign-id 999999999: the frozen 'REFUSED: campaign 999999999 not "
          "found', nothing started",
          (rc_e, "REFUSED: campaign 999999999 not found" in out_e, prov_e.activated),
          (2, True, []))
    rc_h, out_h, prov_h, _ = _act_run(
        apply=True, campaign_id="999999999",
        provider_factory=lambda: _act_provider_raising("999999999"))
    check("cmd_activate --campaign-id 999999999: a LIVE SmartleadError (404, 'Campaign not "
          "found - Invalid campaign_id.') out of provider.campaign() itself is caught as the "
          "same REFUSED, not a crash; nothing started (F14.4 live negative, DS4 step 5)",
          (rc_h, "REFUSED: campaign 999999999 not found" in out_h, prov_h.activated),
          (2, True, []))
    rc_i, out_i, prov_i, _ = _act_run(
        apply=True, provider_factory=lambda: _act_provider_raising("9000001"))
    check(f"cmd_activate --apply: the L4 magnet id read from the Campaigns tab live-404s on "
          f"provider.campaign() (not merely absent from the fake) -> REFUSED campaign not "
          f"found for {act_l4}, nothing started, no crash (F14.4 live negative, DS4 step 5)",
          (rc_i, f"{act_l4}: REFUSED: campaign 9000001 not found" in out_i, prov_i.activated),
          (2, True, []))
    rc_f, out_f, prov_f, _ = _act_run(apply=True, proof=False)
    check("cmd_activate --apply: no applied non-e2e dispatch into a magnet id yet -> REFUSED "
          "(activate only after Luka's first approved magnet dispatch), nothing started "
          "(F26.4 mutation-check target)",
          (rc_f, f"{act_l4}: REFUSED: no applied dispatch report" in out_f, prov_f.activated,
           prov_f.campaign("9000001").status),
          (2, True, [], "draft"))
    rc_g, out_g, prov_g, _ = _act_run(apply=True, batches=())
    check("cmd_activate --apply with no --batch: REFUSED, nothing started",
          (rc_g, "REFUSED: no batch named; pass --batch" in out_g, prov_g.activated),
          (2, True, []))

    # ---- per_lead_picks_for_batch / classify_extra_readback_entry /
    # extra_readback_counts (F15.10, F15.15): the 3 readback counts wave 1
    # left hard-coded 0 (not pushed, enrolled-not-in-Smartlead,
    # in-Smartlead-not-in-any-report).
    check("classify_extra_readback_entry: found live on Smartlead but no report claims it "
         "-> in_smartlead_not_in_report",
          classify_extra_readback_entry(has_enrollment=True, on_smartlead=True),
          "in_smartlead_not_in_report")
    check("classify_extra_readback_entry: not on Smartlead but Attio still carries a live "
         "enrollment -> enrolled_not_in_smartlead",
          classify_extra_readback_entry(has_enrollment=True, on_smartlead=False),
          "enrolled_not_in_smartlead")
    check("classify_extra_readback_entry: neither -> not_pushed (rejected or held)",
          classify_extra_readback_entry(has_enrollment=False, on_smartlead=False),
          "not_pushed")
    check("extra_readback_counts: tallies each bucket",
          extra_readback_counts([
              {"has_enrollment": True, "on_smartlead": True},
              {"has_enrollment": True, "on_smartlead": False},
              {"has_enrollment": False, "on_smartlead": False},
              {"has_enrollment": False, "on_smartlead": False},
          ]),
          {"not_pushed": 2, "enrolled_not_in_smartlead": 1, "in_smartlead_not_in_report": 1})

    with tempfile.TemporaryDirectory() as tmp_plan_dir:
        plan_doc = {
            "allocation": {"groups": [{"rows": [
                {"row": 1, "name": "sales/Leasing/L2/Manager/11-250/magnet"},
                {"row": 2, "name": "sales/Leasing/L2/Manager/11-250/slow-listing"},
            ]}]},
            "picks": [
                {"record_id": "rid-held", "email": "held@acmepm.com", "channel": "Email",
                 "use_case": "magnet", "campaign_row": 1},
                {"record_id": "rid-enrolled", "email": "enrolled@acmepm.com", "channel": "Email",
                 "use_case": "magnet", "campaign_row": 1},
                {"record_id": "rid-smartlead", "email": "onsmartlead@acmepm.com", "channel": "Email",
                 "use_case": "magnet", "campaign_row": 1},
                {"record_id": "rid-non-magnet", "email": "x@acmepm.com", "channel": "Email",
                 "use_case": "slow-listing", "campaign_row": 2},
                {"record_id": "rid-li", "email": "li@acmepm.com", "channel": "LinkedIn",
                 "use_case": "magnet", "campaign_row": 1},
            ],
        }
        with open(os.path.join(tmp_plan_dir, "2026-10-27-test-rb-counts-final-plan.json"), "w") as f:
            json.dump(plan_doc, f)
        picks = per_lead_picks_for_batch("test-rb-counts", runs_dir=tmp_plan_dir)
        check("per_lead_picks_for_batch: only Email picks on a magnet row/use_case, by record_id "
             "(never a non-magnet Email pick or a LinkedIn pick)",
              sorted(p["record_id"] for p in picks),
              sorted(["rid-held", "rid-enrolled", "rid-smartlead"]))
        check("per_lead_picks_for_batch: campaign_name resolved from the allocation row name",
              next(p["campaign_name"] for p in picks if p["record_id"] == "rid-held"),
              "sales/Leasing/L2/Manager/11-250/magnet")
        check("per_lead_picks_for_batch: no final-plan file at all -> [] (never a crash)",
              per_lead_picks_for_batch("no-such-batch-at-all", runs_dir=tmp_plan_dir), [])
        for other in ("2026-10-23-cursor-oct23a-b1-final-plan.json", "2026-10-23-b1-final-plan.json"):
            with open(os.path.join(tmp_plan_dir, other), "w") as f:
                json.dump({"picks": []}, f)
        check("_final_plan_paths: anchored to the FULL label: batch 'b1' never reads another "
              "round's '...-cursor-oct23a-b1-final-plan.json'",
              [os.path.basename(x) for x in _final_plan_paths("b1", runs_dir=tmp_plan_dir)],
              ["2026-10-23-b1-final-plan.json"])

        # ---- _readback_batch end to end: the 3 extra counts, through the
        # real function (F15.10/F15.15 mutation-check target).
        rb_attio = _FakeAttio(
            people=[],
            enrollments=[_fixture_enrollment("e-rb-1", "rid-enrolled",
                                             smartlead_campaign_id="9000002", outcome="Active")])
        rb_provider = _FakeProvider()
        rb_provider.add_lead("9000002", {"email": "onsmartlead@acmepm.com", "custom_variables": {}})
        (real_attio_client_rb, real_provider_rb, real_campaign_ids_rb,
         real_picks_rb) = (_attio_client, _provider, _campaign_ids, per_lead_picks_for_batch)
        globals()["_attio_client"] = lambda **k: rb_attio
        globals()["_provider"] = lambda env, **k: rb_provider
        globals()["_campaign_ids"] = lambda env: {"sales/Leasing/L2/Manager/11-250/magnet": "9000002"}
        globals()["per_lead_picks_for_batch"] = lambda batch, **k: picks
        try:
            buf_rb = io.StringIO()
            with _ctx.redirect_stdout(buf_rb):
                rc_rb_counts = cmd_readback(argparse.Namespace(email=None, batch="test-rb-counts",
                                                               env="prod"))
            out_rb_counts = buf_rb.getvalue()
        finally:
            globals()["_attio_client"] = real_attio_client_rb
            globals()["_provider"] = real_provider_rb
            globals()["_campaign_ids"] = real_campaign_ids_rb
            globals()["per_lead_picks_for_batch"] = real_picks_rb
        check("_readback_batch: the 3 extra counts are no longer hard-coded 0 (F15.10/F15.15 "
             "mutation-check target): 1 not_pushed (rid-held, never enrolled, never on "
             "Smartlead), 1 enrolled_not_in_smartlead (rid-enrolled has a live enrollment but "
             "no Smartlead lead), 1 in_smartlead_not_in_report (rid-smartlead is live on "
             "Smartlead with no enrollment and no report)",
              ("not pushed (rejected or held): 1" in out_rb_counts,
               "enrolled, not in Smartlead: 1" in out_rb_counts,
               "in Smartlead, not in any report: 1" in out_rb_counts),
              (True, True, True))
        check("_readback_batch: a non-zero extra count still blocks 'all equal' even with no "
             "per-send lead lines at all (F15.15)",
              rc_rb_counts, 1)

    # ---- READBACK reads dispatch's `per_lead.paused` too (wave-2b HIGH 2,
    # MEDIUM 5). pat: dispatch's per-push read-back paused him (in
    # `paused`, never in `sends`), enrollment Paused, live in the L2
    # magnet campaign. rej: a rejected pick (no enrollment) who is a
    # Smartlead lead only in the LEGACY campaign 4086413.
    pz_l2 = "sales/Leasing/L2/Manager/11-250/magnet"
    pz_sv = {"_campaign": pz_l2, "_hook_id": "H90", "_magnet_id": "90", "_config_version": "v1",
             "_batch": "rb-paused", "subject_1": "leasing at Atrium",
             "email_1": "Hi Pat,\n\nhook. magnet.\n\nBest,\nLuka", "email_2": "e2",
             "email_3": "e3"}
    pz_review = "Subject: leasing at Atrium\n\nHi Pat,\n\nhook. magnet.\n\nBest,\nLuka"
    with tempfile.TemporaryDirectory() as tmp_pz:
        with open(os.path.join(tmp_pz, "2026-10-27-rb-paused-dispatch.json"), "w") as f:
            json.dump({"applied": True, "started": "2026-10-27T00:00:00Z",
                       "report": {"batch": "rb-paused", "per_lead": {
                           "sends": [], "paused": [{"email": "pat@acmepm.com",
                                                    "field": "email_2"}]}}}, f)
        pz_picks = [{"record_id": "rid-pat", "email": "pat@acmepm.com", "campaign_name": pz_l2},
                    {"record_id": "rid-rej", "email": "rej@acmepm.com", "campaign_name": pz_l2}]
        pz_enr = _fixture_enrollment("e-pat", "rid-pat", smartlead_campaign_id="9000002",
                                     outcome="Paused")
        pz_attio = _FakeAttio(people=[_fixture_person("rid-pat", "pat@acmepm.com",
                                                      send_vars=pz_sv, review_email=pz_review)],
                              enrollments=[pz_enr])
        pz_provider = _FakeProvider()
        pz_provider.add_lead("9000002", {"email": "pat@acmepm.com", "custom_variables": {
            k: pz_sv[k] for k in REQUIRED_VARS}})
        pz_provider.add_lead("4086413", {"email": "rej@acmepm.com", "custom_variables": {}})
        pz_real = (_runs_dir, _attio_client, _provider, _campaign_ids, per_lead_picks_for_batch)
        globals()["_runs_dir"] = lambda: tmp_pz
        globals()["_attio_client"] = lambda **k: pz_attio
        globals()["_provider"] = lambda env, **k: pz_provider
        globals()["_campaign_ids"] = lambda env: {pz_l2: "9000002",
                                                  "sales/Leasing/L4/C-suite/11-250/slow-listing":
                                                  "4086413"}
        globals()["per_lead_picks_for_batch"] = lambda batch, **k: pz_picks
        try:
            buf_pz = io.StringIO()
            with _ctx.redirect_stdout(buf_pz):
                rc_pz = _readback_batch(argparse.Namespace(batch="rb-paused", env="prod"))
            out_pz = buf_pz.getvalue()
            pz_attio.merge("campaign_enrollments", "e-pat", {"outcome": "Active"})
            buf_pz2 = io.StringIO()
            with _ctx.redirect_stdout(buf_pz2):
                rc_pz2 = _readback_batch(argparse.Namespace(batch="rb-paused", env="prod"))
            out_pz2 = buf_pz2.getvalue()
            # The fail-closed backstop: a batch whose one sent lead reads
            # back equal and whose only other pick (rid-rej) would count as
            # information-only 'not pushed', but the magnet campaign ids
            # are unreadable (the Campaigns tab read failed), so the
            # 'in Smartlead' test could not run: never 'all equal'.
            with open(os.path.join(tmp_pz, "2026-10-27-rb-ids-dispatch.json"), "w") as f:
                json.dump({"applied": True, "started": "2026-10-27T01:00:00Z",
                           "report": {"batch": "rb-ids", "per_lead": {"paused": [], "sends": [
                               {"email": "pat@acmepm.com", "campaign": pz_l2,
                                "campaign_id": "9000002", "record_id": "rid-pat",
                                "subject_1": pz_sv["subject_1"]}]}}}, f)
            globals()["_campaign_ids"] = lambda env: {}
            buf_ids = io.StringIO()
            with _ctx.redirect_stdout(buf_ids), _ctx.redirect_stderr(buf_ids):
                rc_ids = _readback_batch(argparse.Namespace(batch="rb-ids", env="prod"))
            out_ids = buf_ids.getvalue()
        finally:
            (globals()["_runs_dir"], globals()["_attio_client"], globals()["_provider"],
             globals()["_campaign_ids"], globals()["per_lead_picks_for_batch"]) = pz_real
        check("_readback_batch: a lead dispatch's read-back paused prints 'paused · <field>' "
              "and counts in paused, never as 'in Smartlead, not in any report' (F15.15)",
              (rc_pz, f"pat@acmepm.com · {pz_l2} · paused · email_2" in out_pz,
               "paused: 1" in out_pz, "in Smartlead, not in any report: 0" in out_pz,
               "READBACK rb-paused: NOT all equal" in out_pz),
              (1, True, True, True, True))
        check("_readback_batch: after 'unpush --fix --resume' (outcome back to Active, fields "
              "equal) the paused lead reads back as a normal equal row and the batch is all "
              "equal again",
              (rc_pz2, f"pat@acmepm.com · {pz_l2} · keys 4 · subject equal" in out_pz2,
               "paused: 0" in out_pz2, "in Smartlead, not in any report: 0" in out_pz2,
               "READBACK rb-paused: all equal" in out_pz2),
              (0, True, True, True, True))
        check("_readback_batch: magnet campaign ids unreadable -> the extra counts are "
              "unverified and the batch is NEVER 'all equal', even with every sent lead equal "
              "(fail closed)",
              (rc_ids, f"pat@acmepm.com · {pz_l2} · keys 4 · subject equal" in out_ids,
               "magnet campaign ids unreadable: the extra counts are unverified" in out_ids,
               "READBACK rb-ids: NOT all equal" in out_ids),
              (1, True, True, True))
        check("_readback_batch: a rejected pick who is a Smartlead lead only in a legacy "
              "campaign counts 'not pushed', never 'in Smartlead' (the test reads the magnet "
              "campaigns' leads, not a global GET /leads/?email=)",
              ("not pushed (rejected or held): 1" in out_pz,
               "not pushed (rejected or held): 1" in out_pz2),
              (True, True))

    # ---- canary (F22.7): canary_guard (every refusal CONTEXT.md §3.14
    # names), select_canary_donor, then cmd_canary end to end through
    # monkeypatched factories (never a real Attio/Smartlead call; the
    # live push itself is a subprocess seam this module always mocks
    # out here).
    check("canary_guard: with no applied non-e2e- dispatch report, it is refused "
         "(F26.4 mutation-check target)",
          canary_guard(has_approved_magnet_dispatch=False, donor_found=True,
                      address_is_e2e=True, push_count=1)[0],
          False)
    check("canary_guard: no donor row found refuses (F26.4 mutation-check target)",
          canary_guard(has_approved_magnet_dispatch=True, donor_found=False,
                      address_is_e2e=True, push_count=1)[0],
          False)
    check("canary_guard: a non-e2e address is refused (F26.4 mutation-check target)",
          canary_guard(has_approved_magnet_dispatch=True, donor_found=True,
                      address_is_e2e=False, push_count=1)[0],
          False)
    check("canary_guard: a routing that would push 2 is refused (F26.4 mutation-check target)",
          canary_guard(has_approved_magnet_dispatch=True, donor_found=True,
                      address_is_e2e=True, push_count=2)[0],
          False)
    check("canary_guard: an unparseable dry-dispatch result (-1) is refused, never a silent pass",
          canary_guard(has_approved_magnet_dispatch=True, donor_found=True,
                      address_is_e2e=True, push_count=-1)[0],
          False)
    check("canary_guard: every condition met clears to push exactly 1",
          canary_guard(has_approved_magnet_dispatch=True, donor_found=True,
                      address_is_e2e=True, push_count=1),
          (True, "ok"))
    check("canary_seed_address: matches canary.is_e2e by construction",
          canary.is_e2e(canary_seed_address("s2")), True)

    # campaign ids as `_cn_run`'s `_campaign_ids` stub names them (L4 cid-0 .. L1 cid-3).
    stage_rows_exact = [{"record_id": "rid-s-exact", "pair": "H90x90", "level": "L2",
                         "campaign_id": "cid-2"}]
    stage_rows_other_level = [{"record_id": "rid-s-other-level", "pair": "H90x90", "level": "L4",
                               "campaign_id": "cid-0"}]
    exerciser_rows_exact = [{"record_id": "rid-x-exact", "pair": "H90x90", "level": "L2",
                             "campaign_id": "cid-2"}]
    check("select_canary_donor: an exact (pair, level) match in the STAGE file wins outright",
          select_canary_donor(stage_rows_exact, exerciser_rows_exact,
                              hook_id="H90", magnet_id="90", level="L2")["record_id"],
          "rid-s-exact")
    check("select_canary_donor: the stage file's own pair match (any level) is preferred over "
         "the exerciser file's exact-level match -- 'stage file first, THEN exerciser' "
         "(F26.4 mutation-check target)",
          select_canary_donor(stage_rows_other_level, exerciser_rows_exact,
                              hook_id="H90", magnet_id="90", level="L2")["record_id"],
          "rid-s-other-level")
    check("select_canary_donor: falls through to the exerciser file only when the stage file "
         "has nothing for this pair at all",
          select_canary_donor([], exerciser_rows_exact,
                              hook_id="H90", magnet_id="90", level="L2")["record_id"],
          "rid-x-exact")
    check("select_canary_donor: no donor anywhere -> None (canary_guard refuses on it, "
         "F26.4 mutation-check target)",
          select_canary_donor([], [], hook_id="H90", magnet_id="90", level="L2"), None)

    cn_seed = canary_seed_address("s2", level="L2", magnet_id="90")
    cn_l2 = _campaign_name_for_level("L2")

    def _cn_out(*, emails=(cn_seed,), routed=None, apply=False, paused=(), bang=False,
                junk=False):
        """A dispatch output in the shape `dispatch execute` really prints:
        progress lines, the indented JSON report, then `per_lead_lines`."""
        if junk:
            return "Traceback (most recent call last):\n  boom"
        from . import dispatch as _d
        sends = [{"record_id": f"r{i}", "email": e, "campaign_id": "cid-2", "campaign": cn_l2}
                 for i, e in enumerate(emails)]
        rep = {"routed": len(sends) if routed is None else routed,
               "per_lead": {"campaigns": ["cid-2"], "sends": sends, "held": {},
                            "paused": list(paused), "pause_failed": []}}
        lines = ["  [routed segment: x (1)]", json.dumps(rep, indent=1)]
        lines += _d.per_lead_lines(rep, apply=apply)
        if bang:
            lines.append(f"!!! PER-LEAD read-back mismatch on email_2 for {cn_seed}")
        return "\n".join(lines)

    def _cn_run(*, stage="s2", magnet="90", level="L2", hook="H90", apply=False,
                has_proof=True, stage_rows=None, exerciser_rows=None, dry_out=None,
                dry_rc=0, apply_out=None, apply_rc=0, prep_result=("canary-rid-xyz", ["prepared"]),
                real_prep=False, attio=None):
        calls: dict = {"dispatch": [], "attio_apply": []}
        fake_attio = attio if attio is not None else _FakeAttio(enrollments=[
            _fixture_enrollment("enr-999", "canary-rid-xyz", smartlead_campaign_id="cid-2")])
        real = (_campaign_ids, _provider, _has_approved_magnet_dispatch, _stage_verified_rows,
                _exerciser_verified_rows, _run_dispatch, _canary_prepare_person, _attio_client)
        globals()["_campaign_ids"] = lambda env: {n: f"cid-{i}" for i, n
                                                  in enumerate(PROD_CAMPAIGN_NAMES)}
        globals()["_provider"] = lambda env, **k: _FakeProvider()
        globals()["_has_approved_magnet_dispatch"] = lambda *a, **k: has_proof
        globals()["_stage_verified_rows"] = lambda s: stage_rows or []
        globals()["_exerciser_verified_rows"] = lambda s: exerciser_rows or []

        def _fake_attio_client(*, apply):
            calls["attio_apply"].append(apply)
            return fake_attio

        def _fake_dispatch(routing, **kw):
            calls["dispatch"].append((routing, dict(kw)))
            if kw.get("apply"):
                return apply_rc, (apply_out if apply_out is not None else _cn_out(apply=True))
            return dry_rc, (dry_out if dry_out is not None else _cn_out())

        def _fake_prep(**kw):
            calls["prep_kw"] = kw
            return prep_result
        globals()["_attio_client"] = _fake_attio_client
        globals()["_run_dispatch"] = _fake_dispatch
        if not real_prep:
            globals()["_canary_prepare_person"] = _fake_prep
        try:
            buf = io.StringIO()
            with _ctx.redirect_stdout(buf), _ctx.redirect_stderr(buf):
                rc = cmd_canary(argparse.Namespace(stage=stage, magnet=magnet, level=level,
                                                   hook=hook, apply=apply))
            return rc, buf.getvalue(), calls, fake_attio
        finally:
            (globals()["_campaign_ids"], globals()["_provider"],
             globals()["_has_approved_magnet_dispatch"], globals()["_stage_verified_rows"],
             globals()["_exerciser_verified_rows"], globals()["_run_dispatch"],
             globals()["_canary_prepare_person"], globals()["_attio_client"]) = real

    # ---- canary_dispatch_check: the gates parse what dispatch printed.
    ck_ok = canary_dispatch_check(_cn_out(), returncode=0, apply=False, seed=cn_seed)
    check("canary_dispatch_check: a real-shaped dry output with only the canary reads "
          "per_lead 1 · other 0 · addr ok",
          (ck_ok["ok"], ck_ok["per_lead"], ck_ok["other"], ck_ok["addr_ok"]), (True, 1, 0, True))
    ck_none = canary_dispatch_check(_cn_out(emails=()), returncode=0, apply=False, seed=cn_seed)
    check("canary_dispatch_check: no address shown at all is NOT an e2e address (never a "
          "vacuous pass)", ck_none["addr_ok"], False)
    ck_other = canary_dispatch_check(_cn_out(routed=3), returncode=0, apply=False, seed=cn_seed)
    check("canary_dispatch_check: other pushes are parsed from the report's routed count",
          ck_other["other"], 2)
    check("canary_dispatch_check: a non-zero exit, a '!!!' line, a read-back pause or an "
          "unparseable output is never ok",
          [canary_dispatch_check(_cn_out(apply=True), returncode=1, apply=True, seed=cn_seed)["ok"],
           canary_dispatch_check(_cn_out(apply=True, bang=True), returncode=0, apply=True,
                                 seed=cn_seed)["ok"],
           canary_dispatch_check(_cn_out(apply=True, paused=[{"email": cn_seed, "field": "email_2"}]),
                                 returncode=0, apply=True, seed=cn_seed)["ok"],
           canary_dispatch_check(_cn_out(junk=True), returncode=0, apply=False, seed=cn_seed)["ok"]],
          [False, False, False, False])
    check("canary_dispatch_check: a send to anyone but the canary's own seed is not addr ok",
          canary_dispatch_check(_cn_out(emails=("lukaeric+e2e-s2-other@naironapp.com",)),
                                returncode=0, apply=False, seed=cn_seed)["addr_ok"], False)
    check("canary_guard: other pushes in the dry dispatch are refused",
          canary_guard(has_approved_magnet_dispatch=True, donor_found=True, address_is_e2e=True,
                       push_count=1, other_pushes=1)[0], False)

    # ---- cmd_canary dry: a dry Attio client, nothing written, no dispatch.
    rc_cn_dry, out_cn_dry, calls_cn_dry, attio_cn_dry = _cn_run(stage_rows=stage_rows_exact,
                                                                real_prep=True)
    check("cmd_canary dry: builds a DRY Attio client only (F22.13 guard)",
          calls_cn_dry["attio_apply"], [False])
    check("cmd_canary dry: creates and merges nothing in Attio and prints what it would create",
          (rc_cn_dry, attio_cn_dry.creates, attio_cn_dry.merges,
           f"would create the canary person {cn_seed}" in out_cn_dry,
           "DRY RUN: nothing written" in out_cn_dry),
          (0, [], [], True, True))
    check("cmd_canary dry: never calls the apply dispatch (nor any dispatch)",
          calls_cn_dry["dispatch"], [])
    rc_cn_dry2, _, calls_cn_dry2, _ = _cn_run(stage_rows=stage_rows_exact)
    check("cmd_canary dry: even with a canary person already found, no dispatch runs",
          (rc_cn_dry2, [kw.get("apply") for _, kw in calls_cn_dry2["dispatch"]]), (0, []))

    # ---- cmd_canary --apply: dry gate first, then the push, then read-back.
    rc_cn_ap, out_cn_ap, calls_cn_ap, _ = _cn_run(stage_rows=stage_rows_exact, apply=True)
    check("cmd_canary --apply: builds a LIVE Attio client", calls_cn_ap["attio_apply"], [True])
    check("cmd_canary --apply: prints the frozen dry line, then 'canary <email> → <campaign> "
          "enrolled <id>' with the enrollment read back from Attio",
          (rc_cn_ap, "dry: PER-LEAD 1 would push · 0 other" in out_cn_ap,
           f"canary {cn_seed} → {cn_l2} enrolled enr-999" in out_cn_ap),
          (0, True, True))
    # DS7 (2026-10-28): this check used to pin `{"people": [rid]}` itself,
    # the routing dispatch cannot route (no segment entry), so the stubbed
    # seam hid the live 'could not parse' refusal. It now pins the REAL
    # builder's output (the fake Attio holds no canary record, so the
    # fallback segment key) AND judges each routing cmd_canary handed the
    # dispatch seam with dispatch's own parsers.
    cn_routing = canary_routing_doc(record_id="canary-rid-xyz", campaign_id="cid-2",
                                    segment_key=CANARY_SEGMENT_KEY_FALLBACK)
    check("cmd_canary --apply: routes ONLY the created canary person (never the donor) to its "
          "--level campaign, dry first then --apply, both with --batch e2e-s2-canary --label "
          "e2e-s2-canary-dispatch",
          calls_cn_ap["dispatch"],
          [(cn_routing, {"batch": "e2e-s2-canary", "label": "e2e-s2-canary-dispatch",
                         "apply": False}),
           (cn_routing, {"batch": "e2e-s2-canary", "label": "e2e-s2-canary-dispatch",
                         "apply": True})])
    check("cmd_canary --apply: every routing it hands dispatch passes dispatch's own routing "
          "contract (a segment entry for cid-2 with the per-lead require, people/"
          "person_campaign/channels for the canary) and is never the people-only shape",
          [(sorted(r) != ["people"],
            canary_routing_problems(r, record_id="canary-rid-xyz", campaign_id="cid-2"))
           for r, _ in calls_cn_ap["dispatch"]],
          [(True, []), (True, [])])
    check("cmd_canary: passes the donor through for render rather than routing to it",
          calls_cn_ap["prep_kw"]["donor"]["record_id"], "rid-s-exact")

    def _cn_refused(**kw):
        rc, out, calls, _ = _cn_run(stage_rows=stage_rows_exact, apply=True, **kw)
        return rc, out, [k.get("apply") for _, k in calls["dispatch"]]
    for why, kw, needle in (
            ("would push 2", {"dry_out": _cn_out(emails=(cn_seed, "lukaeric+e2e-s2-x@naironapp.com"))},
             "not exactly 1"),
            ("other pushes", {"dry_out": _cn_out(routed=2)}, "other lead(s)"),
            ("a non-canary address", {"dry_out": _cn_out(emails=("pat@acmepm.com",))},
             "not an e2e seed"),
            ("an unparseable dry output", {"dry_out": _cn_out(junk=True)}, "could not parse"),
            ("a failed dry run", {"dry_rc": 1}, "dispatch exited 1")):
        rc_r, out_r, applies_r = _cn_refused(**kw)
        check(f"cmd_canary --apply: refused on {why} in the dry dispatch, and the apply "
              f"dispatch never runs (the canary apply gate)",
              (rc_r, needle in out_r, applies_r), (2, True, [False]))
    # DS7 bug #2 (2026-10-28): `_run_dispatch` timing out used to come back
    # as the bare, misleading "could not parse" with no clue it was ever a
    # timeout. A fake `_run_dispatch` returning (-1, "(dispatch could not
    # run: TimeoutExpired ...)"), same as a REAL timeout, must now make
    # `cmd_canary` print that real cause too, not only "could not parse".
    rc_cn_to, out_cn_to, applies_cn_to = _cn_refused(
        dry_rc=-1, dry_out="(dispatch could not run: TimeoutExpired after 900 s)")
    check("cmd_canary --apply: a `_run_dispatch` timeout (rc=-1) is refused with the real "
          "cause (the TimeoutExpired line), not only 'could not parse'",
          (rc_cn_to, "could not parse" in out_cn_to, "TimeoutExpired after 900 s" in out_cn_to,
           applies_cn_to),
          (2, True, True, [False]))
    # Verifier gap (2026-10-28, follow-up on W5q): every check above that
    # pins the real cause onto the dry REFUSED line uses rc=-1 (the
    # `_run_dispatch`-could-not-even-start case). dispatch can also RUN and
    # CRASH (a real traceback, rc=1, nothing parseable). The dry cause
    # condition is `rc == -1 or dry["msg"].startswith("could not parse")` --
    # an OR -- so this must also carry the cause even though rc != -1.
    # Mutating that condition down to `rc == -1` alone would still pass
    # every check above (they're all rc=-1), so it needs its own pin.
    rc_cn_crash, out_cn_crash, applies_cn_crash = _cn_refused(
        dry_rc=1, dry_out="...\nTraceback (most recent call last):\n  File x\nKeyError: x")
    check("cmd_canary --apply: a `_run_dispatch` that RAN but crashed (rc=1, output ending "
          "in a traceback, no parseable report) is refused with the real cause too -- the "
          "dry cause condition must check dry['msg'], not only rc == -1",
          (rc_cn_crash, "could not parse" in out_cn_crash, "rc=1:" in out_cn_crash,
           "KeyError: x" in out_cn_crash, applies_cn_crash),
          (2, True, True, True, [False]))
    check("dispatch_failure_cause: returncode plus the last non-empty lines of dispatch's "
          "output, never empty even on a one-line cause",
          dispatch_failure_cause(-1, "(dispatch could not run: TimeoutExpired after 900 s)"),
          "rc=-1: (dispatch could not run: TimeoutExpired after 900 s)")
    check("dispatch_failure_cause: exactly the last 5 NON-EMPTY lines, joined by ' | ' -- "
          "blank lines are dropped BEFORE the slice, so they never count toward the 5 "
          "(pins both the [-5:] slice width and the blank-line filter at once: slicing to "
          "only the last line, or counting blanks toward the 5, each give a different tail)",
          dispatch_failure_cause(1, "\n".join(["L1", "", "L2", "L3", "", "L4", "L5", "L6", ""])),
          "rc=1: L2 | L3 | L4 | L5 | L6")
    check("DISPATCH_DRY_TIMEOUT_SECS/DISPATCH_APPLY_TIMEOUT_SECS: raised well past the ~120s "
          "measured live canary dispatch, dry >= 600s and apply >= 1200s",
          (DISPATCH_DRY_TIMEOUT_SECS >= 600, DISPATCH_APPLY_TIMEOUT_SECS >= 1200), (True, True))

    # ---- the REAL `_run_dispatch` seam itself (DS7 bug #2 verifier MEDIUM:
    # every other check here fakes `_run_dispatch` wholesale, so putting the
    # pre-fix `timeout=120 if apply else 60` straight back, or hard-coding
    # `timeout = 60`, still passed every check above with exit 0). Mirrors
    # the `_run_email1_prepare` real-seam check (wave 3m): the real function
    # off `_SELFTEST_REAL`, `subprocess.run` faked for this one block only.
    import subprocess as _sp_rd
    real_sp_run_rd = _sp_rd.run
    sp_timeouts_rd: list = []
    _sp_rd.run = lambda argv, **kw: (sp_timeouts_rd.append(kw.get("timeout")),
                                     _sp_rd.CompletedProcess(argv, 0, "ok\n", ""))[1]
    try:
        _SELFTEST_REAL["_run_dispatch"]({"people": {}}, batch="b", label="l", apply=False)
        _SELFTEST_REAL["_run_dispatch"]({"people": {}}, batch="b", label="l", apply=True)
    finally:
        _sp_rd.run = real_sp_run_rd
    check("_run_dispatch: passes DISPATCH_DRY_TIMEOUT_SECS to subprocess.run's own timeout= "
          "when apply=False and DISPATCH_APPLY_TIMEOUT_SECS when apply=True (the real call "
          "site LIVE BUG #2 lives in; a 60s/120s regression here must fail even though the "
          "named constants alone still read >= 600/1200)",
          sp_timeouts_rd, [DISPATCH_DRY_TIMEOUT_SECS, DISPATCH_APPLY_TIMEOUT_SECS])

    def _sp_raise_timeout_rd(argv, **kw):
        raise _sp_rd.TimeoutExpired(argv, kw.get("timeout"))
    _sp_rd.run = _sp_raise_timeout_rd
    try:
        rc_rd_to, out_rd_to = _SELFTEST_REAL["_run_dispatch"]({"people": {}}, batch="b",
                                                               label="l", apply=False)
    finally:
        _sp_rd.run = real_sp_run_rd
    check("_run_dispatch: a REAL subprocess.TimeoutExpired (not a faked caller) comes back "
          "as (-1, '(dispatch could not run: TimeoutExpired after <n> s)') naming the actual "
          "timeout it ran with, the exact line `dispatch_failure_cause` then surfaces",
          (rc_rd_to, out_rd_to),
          (-1, f"(dispatch could not run: TimeoutExpired after {DISPATCH_DRY_TIMEOUT_SECS} s)"))

    rc_cn_bang, out_cn_bang, _, _ = _cn_run(stage_rows=stage_rows_exact, apply=True,
                                            apply_out=_cn_out(apply=True, bang=True), apply_rc=1)
    check("cmd_canary --apply: a failed push ('!!!', non-zero exit) is FAILED, exit 1, never "
          "'enrolled'",
          (rc_cn_bang, "FAILED: canary push" in out_cn_bang, "enrolled" in out_cn_bang),
          (1, True, False))
    # DS7 bug #2: the apply-side FAILED line gets the same real cause as
    # the dry-side REFUSED line (dropping `cause` there, mutation M3,
    # must fail this check even though 'FAILED: canary push' and exit 1
    # are already pinned above).
    rc_cn_faprc, out_cn_faprc, _, _ = _cn_run(
        stage_rows=stage_rows_exact, apply=True, apply_rc=-1,
        apply_out="(dispatch could not run: TimeoutExpired after 1800 s)")
    check("cmd_canary --apply: a `_run_dispatch` timeout at push time (rc=-1) is FAILED with "
          "the real cause (the TimeoutExpired line), never silently just 'not exactly the "
          "canary pushed'",
          (rc_cn_faprc, "FAILED: canary push" in out_cn_faprc,
           "TimeoutExpired after 1800 s" in out_cn_faprc, "enrolled" in out_cn_faprc),
          (1, True, True, False))
    # Verifier gap (2026-10-28, follow-up on W5q): `rc_cn_bang` above (a
    # real-shaped report, rc=1, bangs) and `rc_cn_faprc` above (rc=-1,
    # unparseable) each flip only ONE half of the apply cause's OR
    # condition. Neither pins the crashed-but-RAN case: rc=1 (not -1) AND
    # an unparseable report (a real traceback, no JSON, no 'PER-LEAD n
    # pushed' line) -- the other half of `rc == -1 or
    # live["msg"].startswith("could not parse")`. Mutating that condition
    # down to `rc == -1` alone would still pass both checks above.
    rc_cn_acrash, out_cn_acrash, _, _ = _cn_run(
        stage_rows=stage_rows_exact, apply=True, apply_rc=1,
        apply_out="...\nTraceback (most recent call last):\n  File y\nKeyError: y")
    check("cmd_canary --apply: a `_run_dispatch` that RAN but crashed at push time (rc=1, "
          "output ending in a traceback, no parseable report) is FAILED with the real cause "
          "too -- the apply cause condition must check live['msg'], not only rc == -1",
          (rc_cn_acrash, "FAILED: canary push" in out_cn_acrash, "rc=1:" in out_cn_acrash,
           "KeyError: y" in out_cn_acrash, "enrolled" in out_cn_acrash),
          (1, True, True, True, False))
    rc_cn_pz, out_cn_pz, _, _ = _cn_run(
        stage_rows=stage_rows_exact, apply=True,
        apply_out=_cn_out(apply=True, emails=(), paused=[{"email": cn_seed, "field": "email_2"}]))
    check("cmd_canary --apply: a canary the read-back paused is FAILED, exit 1",
          (rc_cn_pz, "FAILED" in out_cn_pz), (1, True))
    rc_cn_noenr, out_cn_noenr, _, _ = _cn_run(stage_rows=stage_rows_exact, apply=True,
                                              attio=_FakeAttio())
    check("cmd_canary --apply: pushed but no enrollment read back is FAILED, exit 1",
          (rc_cn_noenr, "no enrollment" in out_cn_noenr), (1, True))
    rc_cn_noprep, out_cn_noprep, calls_cn_noprep, _ = _cn_run(
        stage_rows=stage_rows_exact, apply=True, prep_result=(None, ["(create failed)"]))
    check("cmd_canary --apply: a canary person that could not be prepared is refused and "
          "nothing is dispatched (never the donor as a fallback)",
          (rc_cn_noprep, calls_cn_noprep["dispatch"]), (2, []))

    rc_cn_noproof, out_cn_noproof, calls_cn_noproof, _ = _cn_run(stage_rows=stage_rows_exact,
                                                                 has_proof=False, apply=True)
    check("cmd_canary: refused end to end with no approved magnet dispatch, before any "
          "canary person is prepared",
          (rc_cn_noproof, "REFUSED" in out_cn_noproof, "prep_kw" in calls_cn_noproof),
          (2, True, False))
    rc_cn_nodonor, out_cn_nodonor, calls_cn_nodonor, _ = _cn_run(stage_rows=[], exerciser_rows=[],
                                                                 apply=True)
    check("cmd_canary: refused end to end with no donor row found, before any canary person",
          (rc_cn_nodonor, "no donor row found" in out_cn_nodonor, "prep_kw" in calls_cn_nodonor),
          (2, True, False))
    check("canary_seed_address: level/magnet fold into the slug so two canaries in the "
          "same stage never collide on address (F22.7, 'never reused')",
          len({canary_seed_address("s2", level="L2", magnet_id="90"),
               canary_seed_address("s2", level="L1", magnet_id="91")}),
          2)

    stage_rows_magnet_only = [{"record_id": "rid-magnet-only", "pair": "H77x90", "level": "L2"}]
    check("select_canary_donor: with NO --hook (the frozen CLI's own shape), matches by "
         "magnet id alone rather than always missing on an empty pair",
          select_canary_donor(stage_rows_magnet_only, [], magnet_id="90", level="L2")["record_id"],
          "rid-magnet-only")
    check("select_canary_donor: the magnet-only fallback still prefers the stage file "
         "over the exerciser file",
          select_canary_donor(stage_rows_magnet_only,
                              [{"record_id": "rid-x-magnet", "pair": "H1x90", "level": "L2"}],
                              magnet_id="90", level="L2")["record_id"],
          "rid-magnet-only")

    import tempfile as _tmp
    verified_doc = {"run_id": "r1", "batch": "b1", "config_version": "v1",
                    "people": {"rid-verified-1": {"campaign_id": "c1", "hook_id": "H90",
                                                  "magnet_id": "90", "level": "L2"}}}
    fd_vf, path_vf = _tmp.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd_vf, "w", encoding="utf-8") as f:
            json.dump(verified_doc, f)
        loaded = _load_verified_rows(path_vf)
        check("_load_verified_rows: the REAL email1-verified.json shape (a 'people' dict "
             "keyed by record id, CONTEXT.md §3.8) is read, not just the pre-W3 guessed "
             "rows/verified/picks list shape (the bug that made every donor lookup empty)",
              (len(loaded), loaded[0]["record_id"], loaded[0]["pair"]),
              (1, "rid-verified-1", "H90x90"))
    finally:
        try:
            os.unlink(path_vf)
        except OSError:
            pass
    fd_vl, path_vl = _tmp.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd_vl, "w", encoding="utf-8") as f:
            json.dump({"people": {
                "rid-l4": {"campaign_id": "4253751", "campaign_name": PROD_CAMPAIGN_NAMES[0],
                           "hook_id": "H90", "magnet_id": "92"},
                "rid-l3": {"campaign_id": "4253753", "campaign_name": PROD_CAMPAIGN_NAMES[1],
                           "hook_id": "H90", "magnet_id": "92"}}}, f)
        rows_vl = _load_verified_rows(path_vl)
        check("_load_verified_rows: a real row with no `level` gets its level from its own "
              "campaign_name, so an L3 canary takes the L3 donor, not the first same-pair row "
              "(DS7 live rows carry no level)",
              ([r["level"] for r in rows_vl],
               select_canary_donor(rows_vl, [], hook_id="H90", magnet_id="92",
                                   level="L3")["record_id"]),
              (["L4", "L3"], "rid-l3"))
    finally:
        try:
            os.unlink(path_vl)
        except OSError:
            pass

    # ---- canary routing (DS7 live bug, 2026-10-28): the REAL builder,
    # judged by dispatch's OWN routing parsers, never the stubbed seam.
    from . import dispatch as _dsp
    rt_rid, rt_cid = "7a9a0164-canary", "4253751"
    rt_key = "Property Management / no-sub / 11-50 / no-seniority / no-role / no-track"
    rt = canary_routing_doc(record_id=rt_rid, campaign_id=rt_cid, segment_key=rt_key)
    per_lead_require = ["email_1", "email_2", "email_3", "subject_1"]
    check("canary_routing_doc: the real final-routing shape for one per-lead sales person "
          "(segment -> campaigns/require/require_by_campaign, people, channels, "
          "person_channel, person_campaign, empty person_vars/person_vars_expire)",
          rt,
          {rt_key: {"campaigns": [rt_cid], "require": per_lead_require,
                    "require_by_campaign": {rt_cid: per_lead_require}},
           "person_campaign": {rt_rid: rt_cid}, "people": [rt_rid],
           "channels": {rt_cid: "Email"}, "person_channel": {rt_rid: "Email"},
           "person_vars": {}, "person_vars_expire": {}})
    check("canary_routing_doc: carries exactly the reserved keys a planner final-routing "
          "carries (2026-10-06-sm-s2-b1-final-routing.json), plus one segment key",
          sorted(k for k in rt if k != rt_key),
          sorted([_dsp.PEOPLE_KEY, _dsp.CHANNELS_KEY, _dsp.PERSON_CHANNEL_KEY,
                  _dsp.PERSON_CAMPAIGN_KEY, _dsp.PERSON_VARS_KEY, _dsp.PERSON_VARS_EXPIRE_KEY]))
    rt_plan = _dsp.normalize_routing(rt)
    check("canary routing vs dispatch.normalize_routing: one segment routing the level "
          "campaign under the per-lead require set (what dispatch's preflight judges)",
          rt_plan, {rt_key: {"campaigns": [rt_cid], "require": per_lead_require,
                             "require_by_campaign": {rt_cid: per_lead_require}}})
    check("canary routing vs dispatch's people/person_campaign/channel parsers and "
          "narrow_to_person: dispatch offers the canary exactly its one campaign, on Email",
          (_dsp.routing_people(rt), _dsp.routing_person_campaigns(rt),
           _dsp.routing_channels(rt), _dsp.routing_person_channels(rt),
           _dsp.routing_person_vars(rt), _dsp.routing_person_vars_expire(rt),
           _dsp.narrow_to_person(rt_plan[rt_key]["campaigns"], rt_rid,
                                 _dsp.routing_person_campaigns(rt))),
          ({rt_rid}, {rt_rid: rt_cid}, {rt_cid: "Email"}, {rt_rid: "Email"}, {}, {}, [rt_cid]))
    check("canary_routing_problems: the real builder's routing passes dispatch's contract",
          canary_routing_problems(rt, record_id=rt_rid, campaign_id=rt_cid), [])
    people_only = canary_routing_problems({"people": [rt_rid]}, record_id=rt_rid,
                                          campaign_id=rt_cid)
    check("canary_routing_problems: the old people-only routing (the DS7 'could not parse' "
          "bug: dispatch routes nothing) is caught, before any dispatch would run",
          (bool(people_only), any("no segment entry routes campaign" in p for p in people_only),
           _dsp.normalize_routing({"people": [rt_rid]})),
          (True, True, {}))
    check("canary_routing_problems: a routing that offers another campaign, or another "
          "person, is caught",
          [bool(canary_routing_problems(
              canary_routing_doc(record_id=rt_rid, campaign_id="4253753", segment_key=rt_key),
              record_id=rt_rid, campaign_id=rt_cid)),
           bool(canary_routing_problems(
               canary_routing_doc(record_id="someone-else", campaign_id=rt_cid,
                                  segment_key=rt_key),
               record_id=rt_rid, campaign_id=rt_cid))],
          [True, True])
    rt_raises = []
    for kw in ({"record_id": rt_rid, "campaign_id": "", "segment_key": rt_key},
               {"record_id": rt_rid, "campaign_id": rt_cid, "segment_key": ""},
               {"record_id": "", "campaign_id": rt_cid, "segment_key": rt_key},
               {"record_id": rt_rid, "campaign_id": rt_cid, "segment_key": "people"}):
        try:
            canary_routing_doc(**kw)
            rt_raises.append(False)
        except ValueError:
            rt_raises.append(True)
    check("canary_routing_doc: never produces a people-only (or reserved-key) routing: a "
          "blank campaign/segment/record id or a non-segment key raises",
          rt_raises, [True, True, True, True])

    seg_attio = _FakeAttio(
        people=[_fixture_person("p-seg", "lukaeric+e2e-s2-canary-l4-92@naironapp.com",
                                company_id="co-seg")],
        companies=[{"id": {"record_id": "co-seg"}, "values": {
            "niche": [{"option": {"title": "Property Management"}}],
            "employee_range": [{"option": {"title": "51-250"}}]}}])
    check("_canary_segment_key: the canary's key exactly as dispatch computes it "
          "(segment.key_and_facts on the person and their company); the fallback when the "
          "person cannot be read",
          (_canary_segment_key(seg_attio, "p-seg"), _canary_segment_key(_FakeAttio(), "nobody")),
          ("Property Management / no-sub / 51-250 / no-seniority / no-role / no-track",
           CANARY_SEGMENT_KEY_FALLBACK))
    check("CANARY_SEGMENT_KEY_FALLBACK: is the key segment.key_and_facts gives the canary "
          "company `_ensure_canary_company` writes and a canary person",
          _canary_segment_key(_FakeAttio(
              people=[_fixture_person("p-c", "x+e2e-s2-canary@naironapp.com", company_id="co-c")],
              companies=[{"id": {"record_id": "co-c"}, "values": {
                  "niche": [{"option": {"title": "Property Management"}}],
                  "employee_range": [{"option": {"title": "11-50"}}]}}]), "p-c"),
          CANARY_SEGMENT_KEY_FALLBACK)

    check("canary_campaign_refusal: the donor's campaign must be the --level campaign; a "
          "blank tab id or an unknown level refuses; a match clears",
          [bool(canary_campaign_refusal(level="L2", campaign_id="cid-2",
                                        donor={"record_id": "d", "campaign_id": "cid-0"})),
           bool(canary_campaign_refusal(level="L2", campaign_id="",
                                        donor={"record_id": "d", "campaign_id": "cid-2"})),
           bool(canary_campaign_refusal(level="L9", campaign_id="cid-2",
                                        donor={"record_id": "d", "campaign_id": "cid-2"})),
           canary_campaign_refusal(level="L2", campaign_id="cid-2",
                                   donor={"record_id": "d", "campaign_id": "cid-2"})],
          [True, True, True, None])
    rc_cn_xl, out_cn_xl, calls_cn_xl, _ = _cn_run(stage_rows=stage_rows_other_level, apply=True)
    check("cmd_canary --apply: a donor verified for another level's campaign is refused "
          "before any canary person is prepared or dispatched",
          (rc_cn_xl, "must name the same campaign" in out_cn_xl, "prep_kw" in calls_cn_xl,
           calls_cn_xl["dispatch"]),
          (2, True, False, []))

    # ---- canary-clean (F22.9): canary_clean_targets, then cmd_canary_clean
    # end to end through monkeypatched factories.
    check("canary_clean_targets: a real person on interested_leads is never deleted "
         "(F22.9, F26.4 mutation-check target)",
          canary_clean_targets([{"person_id": "p-real", "email": "alex@atrium.example",
                                "company_name": "Atrium", "entry_id": "e-real"}]),
          [])
    check("canary_clean_targets: an e2e-shaped address under a DIFFERENT company is never "
         "deleted (F22.9, F26.4 mutation-check target)",
          canary_clean_targets([{"person_id": "p-lookalike",
                                "email": "bob+e2e-s1-001@naironapp.com",
                                "company_name": "Acme Property Management",
                                "entry_id": "e-lookalike"}]),
          [])
    canary_entry = {"person_id": "p-canary", "email": "bob+e2e-s1-001@naironapp.com",
                   "company_name": canary.CANARY_COMPANY_NAME, "entry_id": "e-canary"}
    check("canary_clean_targets: an e2e address under the canary company IS a target",
          canary_clean_targets([canary_entry]), [canary_entry])

    people_cc = [
        _fixture_person("p-real", "alex@atrium.example", company_id="co-real"),
        _fixture_person("p-canary", "bob+e2e-s1-001@naironapp.com", company_id="co-canary"),
    ]
    companies_cc = [
        {"id": {"record_id": "co-real"}, "values": {"name": [{"value": "Atrium"}]}},
        {"id": {"record_id": "co-canary"},
         "values": {"name": [{"value": canary.CANARY_COMPANY_NAME}]}},
    ]

    def _cc_run(entries_by_label, *, apply=False):
        fake_attio_cc = _FakeAttio(people=people_cc, companies=companies_cc)
        calls_cc: dict = {"deletes": []}
        real_cc = (_canary_clean_list_sources, _resolve_list_id, _list_entries,
                  _delete_list_entry, _attio_client)
        globals()["_attio_client"] = lambda **k: fake_attio_cc
        globals()["_canary_clean_list_sources"] = lambda: [(label, label)
                                                           for label in entries_by_label]
        globals()["_resolve_list_id"] = lambda attio, slug_or_id: slug_or_id
        globals()["_list_entries"] = lambda attio, list_id: entries_by_label[list_id]
        globals()["_delete_list_entry"] = lambda attio, list_id, entry_id: calls_cc[
            "deletes"].append((list_id, entry_id))
        try:
            buf = io.StringIO()
            with _ctx.redirect_stdout(buf), _ctx.redirect_stderr(buf):
                rc = cmd_canary_clean(argparse.Namespace(apply=apply))
            return rc, buf.getvalue(), calls_cc
        finally:
            (globals()["_canary_clean_list_sources"], globals()["_resolve_list_id"],
             globals()["_list_entries"], globals()["_delete_list_entry"],
             globals()["_attio_client"]) = real_cc

    entries_cc = {"interested_leads": [{"entry_id": "e1", "person_id": "p-real"},
                                       {"entry_id": "e2", "person_id": "p-canary"}]}
    rc_cc_dry, out_cc_dry, calls_cc_dry = _cc_run(entries_cc, apply=False)
    check("cmd_canary_clean dry: lists only the canary entry as a delete target, never the "
         "real person on interested_leads (F22.9, F26.4 mutation-check target), and deletes "
         "nothing without --apply",
          ("alex@atrium.example" in out_cc_dry, "bob+e2e-s1-001@naironapp.com" in out_cc_dry,
           calls_cc_dry["deletes"]),
          (False, True, []))
    rc_cc_ap, out_cc_ap, calls_cc_ap = _cc_run(entries_cc, apply=True)
    check("cmd_canary_clean --apply: deletes only the canary entry",
          calls_cc_ap["deletes"], [("interested_leads", "e2")])
    rc_cc_clean, out_cc_clean, _ = _cc_run(
        {"interested_leads": [{"entry_id": "e1", "person_id": "p-real"}]})
    check("cmd_canary_clean: prints '0 canary entries' when clean",
          "0 canary entries" in out_cc_clean, True)

    def _cc_run_unread(*, apply=False):
        real_cc_u = (_canary_clean_list_sources, _resolve_list_id, _list_entries, _attio_client)
        globals()["_attio_client"] = lambda **k: _FakeAttio()
        globals()["_canary_clean_list_sources"] = lambda: [("Campaign queue", "campaign_queue")]
        globals()["_resolve_list_id"] = lambda attio, slug_or_id: slug_or_id

        def _raise(attio, list_id):
            raise RuntimeError("cross-owner list not importable yet")
        globals()["_list_entries"] = _raise
        try:
            buf = io.StringIO()
            with _ctx.redirect_stdout(buf), _ctx.redirect_stderr(buf):
                rc = cmd_canary_clean(argparse.Namespace(apply=apply))
            return rc, buf.getvalue()
        finally:
            (globals()["_canary_clean_list_sources"], globals()["_resolve_list_id"],
             globals()["_list_entries"], globals()["_attio_client"]) = real_cc_u
    rc_cc_unread, out_cc_unread = _cc_run_unread()
    check("cmd_canary_clean: a list that could not be read is NEVER folded into a false "
         "'0 canary entries' all-clear (the bug: a read failure still counted toward a "
         "clean verdict)",
          (rc_cc_unread, "0 canary entries" in out_cc_unread, "could not be read" in out_cc_unread),
          (1, False, True))

    def _cc_paged_run():
        # 501 entries across two pages: a single unpaged 500-limit read
        # would silently drop the 501st (queue.py's own documented bug).
        page1 = [{"id": {"entry_id": f"e{i}"}, "parent_record_id": "p-real"} for i in range(500)]
        page2 = [{"id": {"entry_id": "e500"}, "parent_record_id": "p-canary"}]
        calls_paged: list[dict] = []

        class _PagedAttio:
            dry_run = False

            def _request(self, method, path, body=None):
                calls_paged.append(dict(body or {}))
                offset = (body or {}).get("offset", 0)
                return {"data": page1 if offset == 0 else (page2 if offset == 500 else [])}

            def by_ids(self, object_name, ids):
                wanted = set(ids)
                source = {"people": people_cc, "companies": companies_cc}.get(object_name, [])
                from .attio import Attio
                return {Attio.record_id(r): r for r in source if Attio.record_id(r) in wanted}
        entries = _list_entries(_PagedAttio(), "campaign_queue")
        check("_list_entries: pages past the 500-entry limit (queue.py's own documented bug: "
             "'reading only the first 500 entries made a person queued past entry 500 look "
             "absent'), finding the 501st entry",
              (len(entries), entries[-1]["person_id"], [c.get("offset", 0) for c in calls_paged]),
              (501, "p-canary", [0, 500]))
    _cc_paged_run()

    # ---- exercise-plan (F22.10): exercise_label, exercise_plan_pairs/
    # _not_exercised, then cmd_exercise_plan dry end to end.
    check("exercise_label: stage s1/s3 labels",
          (exercise_label("s1"), exercise_label("s3")), ("e2e-s1-x", "e2e-s3-x"))
    try:
        exercise_label("s2")
        ep_bad_stage_raised = False
    except ValueError:
        ep_bad_stage_raised = True
    check("exercise_label: refuses stage s2 (the real canary, never the exerciser)",
          ep_bad_stage_raised, True)

    live_pairs_s1_full = [("H90", "90"), ("H90", "91"), ("H91", "90"), ("H91", "91")]
    check("exercise_plan_pairs: s1 wants exactly its 4 Live pairs, hook-then-magnet order",
          exercise_plan_pairs("s1", live_pairs_s1_full), live_pairs_s1_full)
    # Luka's 2026-10-29 TEST-set ruling (decisions.md, DS9 stage-3
    # AskUserQuestion: H93 stays Dropped; magnets stay M92+M93) retires
    # the old H93/H92 x 90/91 swap: s3 is now H90/H92 x 92/93. Extras
    # below (the retired H93 pairs, and the stage-1 90/91 magnet pairs
    # on H90/H92) sit in the Live set to prove they're filtered out,
    # never invented into the result.
    live_pairs_s3_full = [("H90", "92"), ("H90", "93"), ("H92", "92"), ("H92", "93"),
                          ("H93", "90"), ("H93", "91"), ("H90", "90"), ("H92", "90")]
    check("exercise_plan_pairs: s3 wants exactly H90x92, H90x93, H92x92, H92x93 (2026-10-29 "
         "TEST-set ruling; H93 is gone -- stays Dropped -- and magnets 92/93 replace the "
         "stage-1 90/91 pair), extras in the Live set never invented into the result",
          exercise_plan_pairs("s3", live_pairs_s3_full),
          [("H90", "92"), ("H90", "93"), ("H92", "92"), ("H92", "93")])
    check("exercise_plan_pairs: a pair this stage wants but isn't actually Live is left out, "
         "never invented (F26.4 mutation-check target)",
          exercise_plan_pairs("s1", [("H90", "90")]), [("H90", "90")])
    check("exercise_plan_not_exercised: the complement -- exactly what's missing from Live",
          exercise_plan_not_exercised("s1", [("H90", "90")]),
          [("H90", "91"), ("H91", "90"), ("H91", "91")])
    check("exercise_plan_not_exercised: s3 uses its OWN magnets (92/93), not s1's "
         "(90/91) -- half the pairs Live (H90x92, H90x93) leaves the H92 half missing "
         "(DS9a mutation-check target: 'not_exercised always uses the s1 magnets')",
          exercise_plan_not_exercised("s3", [("H90", "92"), ("H90", "93")]),
          [("H92", "92"), ("H92", "93")])
    check("exercise_plan_not_exercised: s3 with all 4 of its own pairs Live misses nothing",
          exercise_plan_not_exercised("s3", [("H90", "92"), ("H90", "93"),
                                             ("H92", "92"), ("H92", "93")]),
          [])
    check("exercise_plan_not_exercised: s1 is unaffected by the s3 checks above",
          exercise_plan_not_exercised("s1", [("H90", "90")]),
          [("H90", "91"), ("H91", "90"), ("H91", "91")])

    from .outreach_copy import Pair as _OCPair

    class _FakeCfgForExercise:
        def __init__(self, pairs):
            self._pairs = pairs

        def live_pairs(self):
            return self._pairs

    full_s1_pairs = [_OCPair(hook_id="H90", magnet_id="90", levels=("L1", "L2", "L3", "L4"),
                             always=True),
                     _OCPair(hook_id="H90", magnet_id="91", levels=("L1", "L2", "L3", "L4"),
                             always=False),
                     _OCPair(hook_id="H91", magnet_id="90", levels=("L1", "L2", "L3", "L4"),
                             always=False),
                     _OCPair(hook_id="H91", magnet_id="91", levels=("L1", "L2", "L3", "L4"),
                             always=False)]
    def _ep_cmd(apply):
        """cmd_exercise_plan, a crash folded into rc so a disabled guard
        fails its NAMED check rather than the whole selftest."""
        try:
            return cmd_exercise_plan(argparse.Namespace(stage="s1", apply=apply))
        except Exception as e:
            return f"crash: {type(e).__name__}: {e}"

    real_load_cfg_ep = _load_outreach_copy_config
    real_attio_client_ep = _attio_client
    ep_dry_attio_calls: list = []

    def _ep_dry_attio(**k):
        ep_dry_attio_calls.append(k)
        return _FakeAttio()
    globals()["_load_outreach_copy_config"] = lambda: _FakeCfgForExercise(full_s1_pairs)
    globals()["_attio_client"] = _ep_dry_attio
    try:
        buf_ep = io.StringIO()
        with _ctx.redirect_stdout(buf_ep), _ctx.redirect_stderr(buf_ep):
            rc_ep = _ep_cmd(False)
        out_ep = buf_ep.getvalue()
    finally:
        globals()["_load_outreach_copy_config"] = real_load_cfg_ep
        globals()["_attio_client"] = real_attio_client_ep
    check("cmd_exercise_plan --stage s1 dry: all 4 Live pairs listed under label e2e-s1-x, exit 0",
          (rc_ep, "label e2e-s1-x" in out_ep, out_ep.count("pin_pair=")), (0, True, 4))
    check("cmd_exercise_plan dry: never builds an Attio client at all (the dry gate; F26.4 "
          "mutation-check target, independent of whether ATTIO_API_KEY is set)",
          ep_dry_attio_calls, [])
    check("cmd_exercise_plan dry: prints each pair's canary as +e2e-s1-… and its render-test "
          "seed as +e2e-d1-…",
          ("canary lukaeric+e2e-s1-l4-h90x90@naironapp.com · render-test seed "
           "lukaeric+e2e-d1-l4-h90x90@naironapp.com" in out_ep), True)
    check("canary_person_address_ok: +e2e-s<k>- canaries yes; +e2e-d seeds, probes, W6 "
          "fixture leads and real people no (F22.13: seeds are never Attio people)",
          [canary_person_address_ok(a) for a in (
              "lukaeric+e2e-s1-l4-h90x90@naironapp.com", canary_seed_address("s2", level="L2"),
              "lukaeric+e2e-d1-l4-h90x90@naironapp.com", "lukaeric+e2e-probe1@naironapp.com",
              "lukaeric+e2e-ra-l4@naironapp.com", "pat@acmepm.com")],
          [True, True, False, False, False, False])
    seed_refused = None
    try:
        _create_canary_person(_FakeAttio(), seed="lukaeric+e2e-d1-l4-h90x90@naironapp.com",
                              level="L4", company_id="co")
    except ValueError as e:
        seed_refused = str(e)
    check("_create_canary_person: refuses a +e2e-d seed address before any Attio call",
          bool(seed_refused) and "seeds are never Attio people" in seed_refused, True)

    # F22.10: `_FakeAttio` above never enforces Attio's write-shape rules,
    # so it would have let DS6's live `niche` bug straight through.
    # `_SchemaCheckingAttio` does enforce them — prove both canary
    # creates pass it now, and that reverting `_ensure_canary_company`'s
    # `niche` back to a bare string fails this same check again (a 400
    # `validation_type`, caught here rather than live).
    sc_attio = _SchemaCheckingAttio()
    try:
        sc_company_id = _ensure_canary_company(sc_attio)
        sc_err = None
    except Exception as e:
        sc_company_id, sc_err = None, f"{type(e).__name__}: {e}"
    sc_person_id = None
    if sc_company_id and sc_err is None:
        try:
            sc_person_id = _create_canary_person(
                sc_attio, seed="lukaeric+e2e-s9-l4-schemacheck@naironapp.com",
                level="L4", company_id=sc_company_id)
        except Exception as e:
            sc_err = f"{type(e).__name__}: {e}"
    check("_ensure_canary_company / _create_canary_person: both pass a fake that validates "
          "Attio value shapes like Attio does — a select-multi field given a bare string "
          "raises the same 400 validation_type DS6 hit live; niche as a list is the fix",
          (bool(sc_company_id), bool(sc_person_id), sc_err), (True, True, None))
    check("_SchemaCheckingAttio: the two creates it passed actually sent niche/email_addresses "
          "as lists, never bare strings (the create call this fake validated)",
          [isinstance(v.get(k), list) for o, v in sc_attio.creates
           for k in (v.keys() & {"niche", "email_addresses"})],
          [True, True])

    # The command-level guard, ahead of the one in _create_canary_person: a
    # plan whose canary address came out as a +e2e-d seed is refused
    # before an Attio client is even built, --apply or not.
    real_canary_addr_ep = exercise_canary_address
    ep_seed_attio_calls: list = []
    globals()["_load_outreach_copy_config"] = lambda: _FakeCfgForExercise(full_s1_pairs)
    globals()["exercise_canary_address"] = exercise_seed_address
    globals()["_attio_client"] = lambda **k: (ep_seed_attio_calls.append(k), _FakeAttio())[1]
    try:
        buf_eps = io.StringIO()
        with _ctx.redirect_stdout(buf_eps), _ctx.redirect_stderr(buf_eps):
            rc_eps = _ep_cmd(True)
        out_eps = buf_eps.getvalue()
    finally:
        globals()["_load_outreach_copy_config"] = real_load_cfg_ep
        globals()["_attio_client"] = real_attio_client_ep
        globals()["exercise_canary_address"] = real_canary_addr_ep
    check("cmd_exercise_plan --apply: a canary address that is a +e2e-d seed is REFUSED "
          "before any Attio client is built (F22.13: seeds are never Attio people)",
          (rc_eps, "REFUSED: lukaeric+e2e-d1-" in out_eps, ep_seed_attio_calls),
          (2, True, []))

    globals()["_load_outreach_copy_config"] = lambda: _FakeCfgForExercise([])
    try:
        buf_ep2 = io.StringIO()
        with _ctx.redirect_stdout(buf_ep2), _ctx.redirect_stderr(buf_ep2):
            rc_ep2 = _ep_cmd(False)
        out_ep2 = buf_ep2.getvalue()
    finally:
        globals()["_load_outreach_copy_config"] = real_load_cfg_ep
    check("cmd_exercise_plan: refuses when no Live pair at all can be resolved for this stage",
          (rc_ep2, "REFUSED" in out_ep2), (2, True))

    # ---- exercise_pair_levels with REALISTIC fits (wave 3k): the signal
    # hook (H91 listing in s1, H92 hiring in s3) fits L4,L3,L2 only, the
    # always-fit hook fits all 4 (live config oc-2468ec81e7). A positional
    # L4,L3,L2,L1 spread puts the signal hook's 2nd pair on L1, outside its
    # fit, so email1 prepare would stop it (`email1:no_pair_fits`).
    # Magnets are now per stage too (2026-10-29 TEST-set ruling: s3 is
    # 92/93, not the stage-1 90/91 pair), so this loop reads both maps
    # off EXERCISE_PAIR_HOOKS/EXERCISE_PAIR_MAGNETS rather than a
    # hardcoded ("H93", "H92") / ("90", "91") per stage.
    all4 = ("L4", "L3", "L2", "L1")
    sig3 = ("L4", "L3", "L2")
    for stage_rl, (hook_a, hook_s) in EXERCISE_PAIR_HOOKS.items():
        m0, m1 = EXERCISE_PAIR_MAGNETS[stage_rl]
        fits_rl = {f"{h}x{m}": (all4 if h == hook_a else sig3)
                   for h in (hook_a, hook_s) for m in (m0, m1)}
        got_rl = exercise_pair_levels(list(fits_rl.items()))
        check(f"exercise_pair_levels {stage_rl} realistic fits ({hook_s} L4-L2 only): every pair "
              f"on a level inside its OWN fit (positional spread puts {hook_s}x{m1} on L1)",
              [(k, lvl in fits_rl[k]) for k, lvl in got_rl], [(k, True) for k in fits_rl])
        check(f"exercise_pair_levels {stage_rl} realistic fits: the 4 levels covered, one each, "
              f"L1 included (DS6 'at least one on an L1 or L2 seed')",
              sorted(lvl or "" for _k, lvl in got_rl), ["L1", "L2", "L3", "L4"])
        check(f"exercise_pair_levels {stage_rl} realistic fits: deterministic, the exact spread",
              (got_rl, exercise_pair_levels(list(fits_rl.items()))),
              ([(f"{hook_a}x{m0}", "L4"), (f"{hook_a}x{m1}", "L1"), (f"{hook_s}x{m0}", "L3"),
                (f"{hook_s}x{m1}", "L2")],) * 2)
    check("exercise_pair_levels: every pair fits all 4 levels -> the L4, L3, L2, L1 spread",
          [lvl for _k, lvl in exercise_pair_levels([(k, all4) for k in
                                                     ("H90x90", "H90x91", "H91x90", "H91x91")])],
          ["L4", "L3", "L2", "L1"])
    check("exercise_pair_levels: only signal-hook pairs Live (L4-L2) -> still one on L1 or L2, "
          "distinct levels",
          exercise_pair_levels([("H91x90", sig3), ("H91x91", sig3)]),
          [("H91x90", "L4"), ("H91x91", "L2")])
    check("exercise_pair_levels: a pair no L1-L4 level fits gets None (listed 'not exercised' "
          "by the caller); the lone runnable pair still lands on L1/L2 (L2 first)",
          exercise_pair_levels([("H90x90", all4), ("H91x91", ()), ("H91x90", ("L9",))]),
          [("H90x90", "L2"), ("H91x91", None), ("H91x90", None)])
    real_s1_pairs = [_OCPair(hook_id="H90", magnet_id="90", levels=all4, always=True),
                     _OCPair(hook_id="H90", magnet_id="91", levels=all4, always=True),
                     _OCPair(hook_id="H91", magnet_id="90", levels=sig3, always=False),
                     _OCPair(hook_id="H91", magnet_id="91", levels=sig3, always=False)]
    run_rl, miss_rl = exercise_plan_assignment("s1", real_s1_pairs)
    picks_rl = exercise_plan_picks(run_rl, account_id="co-rl", people_by_pair={},
                                   row_by_name={})
    check("exercise_plan_assignment s1 realistic: the pick builder carries the SAME levels the "
          "dry print shows, each inside its pair's fit, nothing not-exercised",
          ([(p["pin_pair"], p["level"]) for p in picks_rl], miss_rl),
          ([("H90x90", "L4"), ("H90x91", "L1"), ("H91x90", "L3"), ("H91x91", "L2")], []))
    check("exercise_plan_assignment: a wanted pair that isn't Live is listed with its reason",
          exercise_plan_assignment("s1", real_s1_pairs[:3])[1],
          [("H91", "91", "not a Live pair right now: unticked, a side not Live, or no shared "
                          "level")])
    globals()["_load_outreach_copy_config"] = lambda: _FakeCfgForExercise(real_s1_pairs)
    try:
        buf_rl = io.StringIO()
        with _ctx.redirect_stdout(buf_rl), _ctx.redirect_stderr(buf_rl):
            rc_rl = _ep_cmd(False)
        out_rl = buf_rl.getvalue()
    finally:
        globals()["_load_outreach_copy_config"] = real_load_cfg_ep
    check("cmd_exercise_plan --stage s1 dry, realistic fits: H91x91 never on L1; each pair's "
          "printed level sits in its fit; L1 goes to an H90 pair",
          (rc_rl, [ln.split("pin_pair=")[1].split(" -> ")[0] for ln in out_rl.splitlines()
                   if "pin_pair=" in ln]),
          (0, ["H90x90 L4", "H90x91 L1", "H91x90 L3", "H91x91 L2"]))

    check("exercise_plan_listing_days: the middle of H91's 30-69 range (CONTEXT.md §3.14 "
         "'listing days in the middle of H91's range')",
          exercise_plan_listing_days(), 49)
    check("exercise_plan_hiring_title: H92's own title_has, first entry (CONTEXT.md §3.14 "
         "'a hiring post whose title comes from H92's title_has')",
          exercise_plan_hiring_title(), "Leasing Agent")
    facts_doc_ep = exercise_plan_facts_doc(date(2026, 10, 27), account_id="co-ep",
                                           domain="e2e-canary.naironai.com", run_id="r-ep")
    facts_by_name_ep = {f["name"]: f for f in facts_doc_ep["facts"]}
    check("exercise_plan_facts_doc: listing_days is the middle of H91's range",
          facts_by_name_ep["listing_days"]["value"], "49")
    check("exercise_plan_facts_doc: the hiring post is 3 days old and titled from H92's "
         "title_has (F22.10, F26.4 mutation-check target)",
          (facts_by_name_ep["hiring_posted"]["value"], facts_by_name_ep["hiring_title"]["value"]),
          ("2026-10-24", "Leasing Agent"))
    rows_ep = {n: 40 + i for i, n in enumerate(PROD_CAMPAIGN_NAMES)}
    picks_ep = exercise_plan_picks([("H90", "90", "L4"), ("H91", "91", "L3")], account_id="co-ep",
                                   people_by_pair={"H90x90": {"record_id": "p1", "email": "a@x",
                                                             "campaign_id": "c1"}},
                                   row_by_name=rows_ep)
    check("exercise_plan_picks: every pick carries pin_pair (CONTEXT.md §3.14 'each pick "
         "carries pin_pair')",
          [p["pin_pair"] for p in picks_ep], ["H90x90", "H91x91"])
    check("exercise_plan_picks: the real final-plan pick shape: channel Email, use_case "
          "magnet, campaign_row the INT row index",
          [(p.get("channel"), p.get("use_case"), p.get("campaign_row")) for p in picks_ep],
          [("Email", "magnet", 40), ("Email", "magnet", 41)])
    check("exercise_plan_picks: a pair with no canary person yet still gets a pick, never "
         "silently dropped",
          (picks_ep[1]["record_id"], picks_ep[1]["email"]), ("", ""))
    plan_doc_ep = exercise_plan_final_plan_doc(account_id="co-ep", domain="d",
                                               facts_path="f.json", picks=picks_ep,
                                               row_by_name=rows_ep)
    check("exercise_plan_final_plan_doc: the real batch_index.py shape (accounts/facts_paths/"
         "picks/allocation) with allocation.groups[].rows naming each pick's row",
          (set(plan_doc_ep), sorted(r["row"] for g in plan_doc_ep["allocation"]["groups"]
                                    for r in g["rows"])),
          ({"accounts", "facts_paths", "picks", "allocation"}, [40, 41]))

    # ---- wave 3m (1): email1 prepare's argv. DS6 ran `email1 prepare
    # --batch e2e-s1-x` alone -> `the following arguments are required:
    # --plan`. The argv mirrors batch-to-review-v5.js step 1.
    check("email1_prepare_argv: --plan <final plan>, one --facts per facts_paths entry, "
          "--batch <label>, --label <label>-email1 (v5 step 1; wave 3m, F26.4 mutation target)",
          email1_prepare_argv("e2e-s1-x", "tools/planner/runs/d-e2e-s1-x-final-plan.json",
                              ["tools/research/runs/d-e2e-s1-x-facts.json",
                               "tools/research/runs/d-hiring-facts.json"]),
          ["-m", "tools.research", "email1", "prepare",
           "--plan", "tools/planner/runs/d-e2e-s1-x-final-plan.json",
           "--facts", "tools/research/runs/d-e2e-s1-x-facts.json",
           "--facts", "tools/research/runs/d-hiring-facts.json",
           "--batch", "e2e-s1-x", "--label", "e2e-s1-x-email1"])
    import subprocess as _sp_w3m
    real_sp_run_w3m = _sp_w3m.run
    sp_calls_w3m: list = []
    _sp_w3m.run = lambda argv, **kw: (sp_calls_w3m.append((list(argv), kw.get("cwd"))),
                                      _sp_w3m.CompletedProcess(argv, 0, "run r1\n", ""))[1]
    try:
        rc_sp_w3m = _SELFTEST_REAL["_run_email1_prepare"](
            "e2e-s1-x", "tools/planner/runs/p.json", ["tools/research/runs/f.json"])
    finally:
        _sp_w3m.run = real_sp_run_w3m
    check("_run_email1_prepare: runs python3 + email1_prepare_argv with cwd the repo root "
          "(so the plan's repo-relative facts_paths resolve; wave 3m)",
          (rc_sp_w3m, sp_calls_w3m),
          ((0, "run r1\n"), [([sys.executable] + email1_prepare_argv(
              "e2e-s1-x", "tools/planner/runs/p.json", ["tools/research/runs/f.json"]),
              _repo_root())]))
    check("_repo_rel: a path under the repo is repo-relative; one outside stays absolute",
          (_repo_rel(os.path.join(_repo_root(), "tools", "research", "runs", "x.json")),
           _repo_rel("/nonexistent-w3m/x.json")),
          (os.path.join("tools", "research", "runs", "x.json"), "/nonexistent-w3m/x.json"))
    summary_w3m = email1_prepare_summary(
        "run 2026-10-28-e2e-s1-x-email1\n/r/prompts/email1-01.md\n"
        "email1  arrived 4  passed 3  stopped 1  BALANCED\n"
        "-- email1 stopped, by reason --\n  email1:no_pair_fits  (1)  p4\n"
        "report /r/2026-10-28-e2e-s1-x-email1-prepare.json")
    check("email1_prepare_summary: run id, prompt paths, the ledger counts and the stop lines "
          "(never the trailing report line)",
          summary_w3m, {"run_id": "2026-10-28-e2e-s1-x-email1",
                        "prompts": ["/r/prompts/email1-01.md"], "ledger": (4, 3, 1),
                        "stops": ["email1:no_pair_fits  (1)  p4"]})

    # ---- wave 3m (2): the facts fixture through the REAL loader
    # (tools/research/facts.py) and the REAL email1.prepare, in-process: a
    # temp root, a fake Attio (`by_ids` only), no network, no process.
    import tempfile as _tmp_w3m
    import shutil as _sh_w3m
    w3m_tmp = _tmp_w3m.mkdtemp(prefix="exercise-facts-selftest-")
    w3m_today = date(2026, 10, 28)
    w3m_doc = exercise_plan_facts_doc(w3m_today, account_id="co-w3m", domain=_CANARY_DOMAIN,
                                      run_id="r-w3m")

    class _W3mAttio:
        """email1.prepare's Attio seam: `by_ids` for the canary company's name."""
        def by_ids(self, obj, ids):
            return {i: {"values": {"name": [{"value": canary.CANARY_COMPANY_NAME}]}} for i in ids}

    def _w3m_load(doc, name):
        path = os.path.join(w3m_tmp, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1)
        try:
            from ..research import facts as rfacts
            return len(rfacts.load_facts(path)), ""
        except Exception as e:  # a crash is this check's failure, named
            return None, f"{type(e).__name__}: {e}"

    def _w3m_values(path, day):
        try:
            from ..research import facts as rfacts
            return rfacts.facts_for_files([path], account_id="co-w3m", today=day)
        except Exception as e:
            return f"{type(e).__name__}: {e}"

    def _w3m_ttl():
        try:
            from ..research import facts as rfacts
            return rfacts.LISTING_TTL_DAYS
        except Exception as e:
            return f"{type(e).__name__}: {e}"

    def _w3m_prepare(stage):
        """The exerciser's own picks + plan + facts for `stage` against the
        real outreach copy config, through the real email1.prepare.
        `(runnable pairs, ledger, stop lines, prepare error)`."""
        try:
            from ..research import email1 as e1
            from . import outreach_copy as oc_w3m
            runnable, _missing = exercise_plan_assignment(stage, oc_w3m.load().live_pairs())
            label = exercise_label(stage)
            people = {f"{h}x{m}": {"record_id": f"p-w3m-{stage}-{i}",
                                   "email": exercise_canary_address(stage, lv, f"{h}x{m}"),
                                   "campaign_id": f"cid-{lv}"}
                      for i, (h, m, lv) in enumerate(runnable)}
            rows = {n: 30 + i for i, n in enumerate(PROD_CAMPAIGN_NAMES)}
            picks = exercise_plan_picks(runnable, account_id="co-w3m", people_by_pair=people,
                                        row_by_name=rows)
            facts_path = os.path.join(w3m_tmp, f"{stage}-facts.json")
            plan_path = os.path.join(w3m_tmp, f"{stage}-final-plan.json")
            for path, doc in ((facts_path, exercise_plan_facts_doc(
                    w3m_today, account_id="co-w3m", domain=_CANARY_DOMAIN, run_id=f"r-{stage}")),
                    (plan_path, exercise_plan_final_plan_doc(
                        account_id="co-w3m", domain=_CANARY_DOMAIN, facts_path=facts_path,
                        picks=picks, row_by_name=rows))):
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(doc, f, indent=1)
            res = e1.prepare(plan_path, batch=label, facts=[facts_path],
                             label=f"{label}-email1-selftest", today=w3m_today.isoformat(),
                             root=os.path.join(w3m_tmp, "runs"), attio=_W3mAttio())
            text, _code = e1.render(res, "prepare")
            s = email1_prepare_summary(text)
            return len(runnable), s["ledger"], s["stops"], res.get("error")
        except Exception as e:
            return None, None, [], f"{type(e).__name__}: {e}"

    try:
        check("exercise_plan_facts_doc: passes tools/research/facts.py load_facts exactly "
              "(every _REQUIRED key incl. source_url and evidence, only _ALLOWED keys; wave 3m, "
              "F26.4 mutation target)",
              _w3m_load(w3m_doc, "facts.json"), (7, ""))
        check("exercise_plan_facts_doc: expires_at = found_at + facts.py's LISTING_TTL_DAYS "
              "(hiring.py's TTL is the same), found_at today",
              (_w3m_ttl(), sorted({(f.get("found_at"), f.get("expires_at"))
                                   for f in w3m_doc["facts"]})),
              (EXERCISE_FACT_TTL_DAYS, [("2026-10-28", "2026-10-30")]))
        check("exercise_plan_facts_doc: every source_url on the canary's own domain, every "
              "evidence says synthetic canary fixture (never a real firm's page)",
              sorted({(str(f.get("source_url")).startswith(f"https://{_CANARY_DOMAIN}/"),
                       "Synthetic end-to-end canary fixture" in str(f.get("evidence")))
                      for f in w3m_doc["facts"]}),
              [(True, True)])
        facts_file_w3m = os.path.join(w3m_tmp, "facts.json")
        check("exercise_plan_facts_doc: facts_for_files reads both sets alive today: with_days "
              "listing in H91's range, a hiring post from H92's title_has on LinkedIn",
              _w3m_values(facts_file_w3m, "2026-10-28"),
              {"listing_category": "with_days", "listing_name": "234 Canary Row",
               "listing_days": "49", "hiring_category": "hiring", "hiring_title": "Leasing Agent",
               "hiring_board": "LinkedIn", "hiring_posted": "2026-10-25"})
        check("exercise_plan_facts_doc: dead on its expires_at date (the 48 h TTL holds)",
              _w3m_values(facts_file_w3m, "2026-10-30"), {})
        for stage_w3m in ("s1", "s3"):
            n_w3m, ledger_w3m, stops_w3m, err_w3m = _w3m_prepare(stage_w3m)
            check(f"exercise-plan {stage_w3m}: the REAL email1.prepare on the exerciser's own "
                  f"plan + facts passes every runnable canary, 0 stopped, no bad_input "
                  f"(wave 3m, F22.10/F11.10)",
                  (ledger_w3m, stops_w3m, err_w3m),
                  ((n_w3m, n_w3m, 0) if n_w3m is not None else "prepare crashed", [], None))
    finally:
        _sh_w3m.rmtree(w3m_tmp, ignore_errors=True)

    # ---- cmd_exercise_plan --apply end to end: a tempdir stands in for
    # tools/planner/runs and tools/research/runs, a recording fake Attio
    # for Attio, a fake for email1 prepare (never a process).
    import tempfile as _tmp_ep
    ep_tmp = _tmp_ep.mkdtemp(prefix="exercise-plan-selftest-")
    real_ep = (_load_outreach_copy_config, _attio_client, _campaign_ids, _planner_runs_dir,
               _research_runs_dir, _run_email1_prepare, _campaign_sheet_rows)
    ep_attio = _FakeAttio()
    ep_attio_calls: list = []
    ep_prepare_calls: list = []
    globals()["_load_outreach_copy_config"] = lambda: _FakeCfgForExercise(full_s1_pairs)
    globals()["_attio_client"] = lambda **k: (ep_attio_calls.append(k), ep_attio)[1]
    globals()["_campaign_ids"] = lambda env: {n: f"cid-{i}" for i, n in enumerate(PROD_CAMPAIGN_NAMES)}
    globals()["_campaign_sheet_rows"] = lambda: {n: 30 + i for i, n in enumerate(PROD_CAMPAIGN_NAMES)}
    globals()["_planner_runs_dir"] = lambda: os.path.join(ep_tmp, "planner-runs")
    globals()["_research_runs_dir"] = lambda: os.path.join(ep_tmp, "research-runs")
    globals()["_run_email1_prepare"] = lambda label, plan, facts: (
        ep_prepare_calls.append((label, plan, list(facts))),
        (0, "run e2e-s1-x-email1-r1\n/tmp/r/prompts/email1-01.md\n"
            "email1  arrived 4  passed 4  stopped 0  BALANCED"))[1]
    try:
        buf_ep3 = io.StringIO()
        with _ctx.redirect_stdout(buf_ep3), _ctx.redirect_stderr(buf_ep3):
            rc_ep3 = _ep_cmd(True)
        out_ep3 = buf_ep3.getvalue()
        today_ep = date.today().isoformat()
        plan_path_ep = os.path.join(ep_tmp, "planner-runs", f"{today_ep}-e2e-s1-x-final-plan.json")
        facts_path_ep = os.path.join(ep_tmp, "research-runs", f"{today_ep}-e2e-s1-x-facts.json")
        # Real name (F22.10/DS6 archive fix): reject_drafts.py and
        # dispatch.sh both read "-final-routing.json", never "-routing.json".
        routing_path_ep = os.path.join(ep_tmp, "planner-runs",
                                       f"{today_ep}-e2e-s1-x-final-routing.json")
        files_ep = all(os.path.exists(p) for p in (plan_path_ep, facts_path_ep, routing_path_ep))
        roundtrip_ep = per_lead_picks_for_batch("e2e-s1-x")

        def _load_ep(path, empty):
            try:
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, ValueError):
                return empty
        written_plan_ep = _load_ep(plan_path_ep, {"picks": []})
        written_facts_ep = _load_ep(facts_path_ep, {"facts": []})
        written_routing_ep = _load_ep(routing_path_ep, {})

        # DS6 archive fix proof: reject_drafts.py's OWN `load()` and
        # `owned()` (never this selftest's `_load_ep` or a re-implemented
        # guard) against the exact files cmd_exercise_plan just wrote, with
        # a fake `send_vars` standing in for the live render/approve step
        # (which cmd_exercise_plan never runs itself -- that is a separate
        # live writer/verifier/render step, per its own printed "remaining"
        # line). Proves every canary is `owned()` once render has run,
        # never that reject_drafts' other guards (enrollment timing, the
        # batch match) are exercised here too.
        import importlib.util as _ilu_ep
        from . import dispatch as _rd_dispatch_ep
        from . import sales_send as _rd_ss_ep
        _rd_spec_ep = _ilu_ep.spec_from_file_location(
            "reject_drafts_under_test_ep",
            os.path.join(_repo_root(), "context", "process", "workflows", "batch",
                        "reject_drafts.py"))
        _rd_mod_ep = _ilu_ep.module_from_spec(_rd_spec_ep)
        _rd_spec_ep.loader.exec_module(_rd_mod_ep)
        rd_loaded_routing_ep = _rd_mod_ep.load(routing_path_ep)
        rd_loaded_plan_ep = _rd_mod_ep.load(plan_path_ep)
        rd_names_ep = _rd_mod_ep.row_names(rd_loaded_plan_ep)
        rd_routing_people_ep = set(rd_loaded_routing_ep.get("people") or [])
        rd_owned_ep = []
        for p in rd_loaded_plan_ep.get("picks") or []:
            row_name_ep = rd_names_ep.get(p.get("campaign_row"))
            sv_ep = {_rd_ss_ep.SV_CAMPAIGN: row_name_ep, _rd_ss_ep.SV_BATCH: "e2e-s1-x",
                     "subject_1": "x", "email_1": "x", "email_2": "x", "email_3": "x"}
            rec_ep = {"id": {"record_id": p["record_id"]},
                     "values": {_rd_dispatch_ep.HOOK_STATUS: [{"option": {"title": "draft"}}],
                               _rd_dispatch_ep.SEND_VARS: [{"value": json.dumps(sv_ep)}]}}
            ok_ep, why_ep = _rd_mod_ep.owned("e2e-s1-x", p, rec_ep, names=rd_names_ep,
                                            routing_people=rd_routing_people_ep, li_ids=set(),
                                            enrollments=[], started=0.0)
            rd_owned_ep.append((p.get("pin_pair"), ok_ep, why_ep))
    finally:
        (globals()["_load_outreach_copy_config"], globals()["_attio_client"],
         globals()["_campaign_ids"], globals()["_planner_runs_dir"],
         globals()["_research_runs_dir"], globals()["_run_email1_prepare"],
         globals()["_campaign_sheet_rows"]) = real_ep
        import shutil as _shutil_ep
        _shutil_ep.rmtree(ep_tmp, ignore_errors=True)
    ep_people = sorted(v["email_addresses"][0] for o, v in ep_attio.creates if o == "people")
    check("cmd_exercise_plan --apply: creates one canary person per Live pair, each at a "
          "+e2e-s1-… address, never a +e2e-d seed (F22.10, F22.13)",
          (rc_ep3, ep_people),
          (0, sorted(f"lukaeric+e2e-s1-{lv}-{pk}@naironapp.com" for lv, pk in
                     (("l4", "h90x90"), ("l3", "h90x91"), ("l2", "h91x90"), ("l1", "h91x91")))))
    check("cmd_exercise_plan --apply: one live Attio client, the canary company created under "
          "its own name",
          (ep_attio_calls, [v.get("name") for o, v in ep_attio.creates if o == "companies"]),
          ([{"apply": True}], [canary.CANARY_COMPANY_NAME]))
    check("cmd_exercise_plan --apply: writes the final plan, facts and routing fixtures under "
         "e2e-s1-x, the routing as <date>-<label>-final-routing.json (F22.10/DS6 archive fix: "
         "reject_drafts.py and dispatch.sh both read that name, not a bare -routing.json)",
          files_ep, True)
    check("cmd_exercise_plan --apply: the written routing's `people` list is exactly the 4 "
          "canaries' own record ids (DS6 archive fix: reject_drafts' ownership guard reads "
          "routing.get('people'); no `people` key read as unbounded, never these 4)",
          sorted(written_routing_ep.get("people") or []),
          sorted(p["record_id"] for p in written_plan_ep["picks"]))
    check("cmd_exercise_plan --apply: the written routing's `person_campaign` still carries "
          "one campaign id per canary (unchanged by the fix)",
          written_routing_ep.get("person_campaign"),
          {p["record_id"]: p["campaign_ids"][0] for p in written_plan_ep["picks"]})
    check("cmd_exercise_plan --apply: the written routing also carries channels/person_channel "
          "(every pick Email) and the two per-lead-vars keys review.render() reads, matching "
          "the real final-routing.json shape (test_reject_drafts.py's own fixture agrees: "
          "`{'people': ..., 'person_campaign': ...}`)",
          (set(written_routing_ep.get("channels") or {}).issuperset(
              written_routing_ep.get("person_campaign", {}).values()),
           all(v == "Email" for v in (written_routing_ep.get("person_channel") or {}).values()),
           written_routing_ep.get("person_vars"), written_routing_ep.get("person_vars_expire")),
          (True, True, {}, {}))
    check("cmd_exercise_plan --apply: reject_drafts.py's OWN load() reads the written routing "
          "and final plan files with no error (the DS6 archive crash was a FileNotFoundError "
          "on the old -routing.json name)",
          (rd_loaded_routing_ep.get("people") is not None, bool(rd_loaded_plan_ep.get("picks"))),
          (True, True))
    check("cmd_exercise_plan --apply: reject_drafts.py's OWN owned() calls all 4 canaries owned "
          "once their send_vars match the pick's campaign row and this batch (the DS6 archive "
          "run skipped all 4 as 'not in the routing' before this fix)",
          sorted(rd_owned_ep),
          sorted((pp, True, "") for pp in ("H90x90", "H90x91", "H91x90", "H91x91")))
    check("cmd_exercise_plan --apply: the written plan round-trips through this module's own "
          "per_lead_picks_for_batch (Email per-lead picks on the 4 magnet rows)",
          sorted((p["email"], p["campaign_name"]) for p in roundtrip_ep),
          sorted((f"lukaeric+e2e-s1-{lv.lower()}-{pk}@naironapp.com", _campaign_name_for_level(lv))
                 for lv, pk in (("L4", "h90x90"), ("L3", "h90x91"), ("L2", "h91x90"),
                                ("L1", "h91x91"))))
    check("cmd_exercise_plan --apply: the written final plan's picks all carry pin_pair and "
          "the sheet row index",
          sorted((p["pin_pair"], p["campaign_row"]) for p in written_plan_ep["picks"]),
          [("H90x90", 30), ("H90x91", 31), ("H91x90", 32), ("H91x91", 33)])
    written_facts_by_name_ep = {r["name"]: r["value"] for r in written_facts_ep["facts"]}
    check("cmd_exercise_plan --apply: the written facts fixture holds the H91-range listing "
         "days and the H92-titled 3-day-old hiring post",
          (written_facts_by_name_ep.get("listing_days"),
           written_facts_by_name_ep.get("hiring_title")),
          ("49", "Leasing Agent"))
    check("cmd_exercise_plan --apply: runs email1 prepare --batch e2e-s1-x through its seam "
          "on the final plan it just wrote and that plan's own facts_paths, and reports it "
          "(wave 3m)",
          (ep_prepare_calls, "email1 prepare --batch e2e-s1-x: ok" in out_ep3),
          ([("e2e-s1-x", plan_path_ep, list(written_plan_ep.get("facts_paths") or []))], True))
    check("cmd_exercise_plan --apply: the plan's facts_paths names the facts fixture it wrote, "
          "so prepare's --facts is in the plan (F8.8)",
          written_plan_ep.get("facts_paths"), [facts_path_ep])
    check("cmd_exercise_plan --apply: prints prepare's run id, prompt paths and ledger line "
          "(wave 3m)",
          ("    run e2e-s1-x-email1-r1" in out_ep3,
           "    prompt /tmp/r/prompts/email1-01.md" in out_ep3,
           "    email1 arrived 4 passed 4 stopped 0" in out_ep3),
          (True, True, True))
    # A failed email1 prepare must surface as a non-zero exit (the loop
    # reads the rc), never a quiet 0 after the fixtures were written.
    ep_tmp_fail = _tmp_ep.mkdtemp(prefix="exercise-plan-selftest-fail-")
    globals()["_load_outreach_copy_config"] = lambda: _FakeCfgForExercise(full_s1_pairs)
    globals()["_attio_client"] = lambda **k: _FakeAttio()
    globals()["_campaign_ids"] = lambda env: {n: f"cid-{i}" for i, n in enumerate(PROD_CAMPAIGN_NAMES)}
    globals()["_campaign_sheet_rows"] = lambda: {n: 30 + i for i, n in enumerate(PROD_CAMPAIGN_NAMES)}
    globals()["_planner_runs_dir"] = lambda: os.path.join(ep_tmp_fail, "planner-runs")
    globals()["_research_runs_dir"] = lambda: os.path.join(ep_tmp_fail, "research-runs")
    globals()["_run_email1_prepare"] = lambda label, plan, facts: (3, "prepare\nwriter subagent missing")
    try:
        buf_ep4 = io.StringIO()
        with _ctx.redirect_stdout(buf_ep4), _ctx.redirect_stderr(buf_ep4):
            rc_ep4 = _ep_cmd(True)
        out_ep4 = buf_ep4.getvalue()
    finally:
        (globals()["_load_outreach_copy_config"], globals()["_attio_client"],
         globals()["_campaign_ids"], globals()["_planner_runs_dir"],
         globals()["_research_runs_dir"], globals()["_run_email1_prepare"],
         globals()["_campaign_sheet_rows"]) = real_ep
        _shutil_ep.rmtree(ep_tmp_fail, ignore_errors=True)
    check("cmd_exercise_plan --apply: a failed email1 prepare exits 1 and prints FAILED with "
          "its rc and last line",
          (rc_ep4, "email1 prepare --batch e2e-s1-x: FAILED (rc=3)" in out_ep4,
           "writer subagent missing" in out_ep4),
          (1, True, True))
    # A prepare that exits 0 but stops a canary leaves its pair unexercised:
    # that must be a non-zero exit and a loud line too, never a quiet ok.
    ep_tmp_part = _tmp_ep.mkdtemp(prefix="exercise-plan-selftest-partial-")
    globals()["_load_outreach_copy_config"] = lambda: _FakeCfgForExercise(full_s1_pairs)
    globals()["_attio_client"] = lambda **k: _FakeAttio()
    globals()["_campaign_ids"] = lambda env: {n: f"cid-{i}" for i, n in enumerate(PROD_CAMPAIGN_NAMES)}
    globals()["_campaign_sheet_rows"] = lambda: {n: 30 + i for i, n in enumerate(PROD_CAMPAIGN_NAMES)}
    globals()["_planner_runs_dir"] = lambda: os.path.join(ep_tmp_part, "planner-runs")
    globals()["_research_runs_dir"] = lambda: os.path.join(ep_tmp_part, "research-runs")
    globals()["_run_email1_prepare"] = lambda label, plan, facts: (
        0, "run r-part\n/r/prompts/email1-01.md\nemail1  arrived 4  passed 3  stopped 1  BALANCED\n"
           "-- email1 stopped, by reason --\n  email1:no_pair_fits  (1)  p4\nreport /r/x.json")
    try:
        buf_ep5 = io.StringIO()
        with _ctx.redirect_stdout(buf_ep5), _ctx.redirect_stderr(buf_ep5):
            rc_ep5 = _ep_cmd(True)
        out_ep5 = buf_ep5.getvalue()
    finally:
        (globals()["_load_outreach_copy_config"], globals()["_attio_client"],
         globals()["_campaign_ids"], globals()["_planner_runs_dir"],
         globals()["_research_runs_dir"], globals()["_run_email1_prepare"],
         globals()["_campaign_sheet_rows"]) = real_ep
        _shutil_ep.rmtree(ep_tmp_part, ignore_errors=True)
    check("cmd_exercise_plan --apply: prepare rc 0 with a stopped canary exits 1, prints FAILED, "
          "the stop reason and the !!! line (wave 3m)",
          (rc_ep5, "email1 prepare --batch e2e-s1-x: FAILED (rc=0)" in out_ep5,
           "stopped: email1:no_pair_fits  (1)  p4" in out_ep5,
           "!!! 1 of 4 canaries stopped in email1 prepare" in out_ep5),
          (1, True, True, True))

    # ---- unpush --fix (via the fake provider directly, pure-ish)
    fake_provider2 = _FakeProvider()
    fake_provider2.add_lead("9000001", {"email": "stale@acmepm.com",
                                        "custom_variables": {"subject_1": "old subj",
                                                             "email_1": "old body", "email_2": "x",
                                                             "email_3": "y"}})
    fixed_review = "Subject: new subj\n\nnew body here."
    fixed_sv = {"email_2": "x2", "email_3": "y2"}
    cv2 = per_lead_vars(fixed_review, fixed_sv)
    fake_provider2.delete_lead("9000001", "stale@acmepm.com")
    fake_provider2.add_lead("9000001", {"email": "stale@acmepm.com", "custom_variables": cv2})
    after = fake_provider2._leads["stale@acmepm.com"]["custom_fields"]
    check("unpush --fix's rewrite path (delete+re-add) lands the new fields",
          fields_equal(cv2, after), {k: True for k in REQUIRED_VARS})

    # ---- cmd_unpush / _unpush_one, for real (not re-implemented by hand): the
    # enrollment write, the SENT-row refusal, --fix --resume's own guard, and
    # the exit code on a refusal.
    real_attio_client2, real_provider2, real_campaign_ids2 = _attio_client, _provider, _campaign_ids
    up_sv = {"_campaign": "sales/Leasing/L4/C-suite/11-250/magnet", "email_2": "x2", "email_3": "y2"}
    up_review = "Subject: new subj\n\nnew body here."

    def _up_run(outcome, *, email="stale@acmepm.com", fix=False, resume=False,
               active_ok=False, campaign_active=False, sent_history=None,
               first_name="", last_name="", company_id="", companies=()):
        import dataclasses
        person = _fixture_person("up1", email, send_vars=up_sv, review_email=up_review,
                                 first_name=first_name, last_name=last_name,
                                 company_id=company_id)
        enrollment = _fixture_enrollment("enr1", "up1", smartlead_campaign_id="9000001",
                                         outcome=outcome)
        fake_provider = _FakeProvider()
        if campaign_active:
            fake_provider._campaigns["9000001"] = dataclasses.replace(
                fake_provider._campaigns["9000001"], status="active")
        fake_provider.add_lead("9000001", {"email": email,
                                           "custom_variables": {"subject_1": "old subj",
                                                                "email_1": "old body",
                                                                "email_2": "x", "email_3": "y"}})
        if sent_history is not None:
            lead_id = fake_provider._leads[email]["id"]
            fake_provider._message_history[lead_id] = sent_history
        fake_attio = _FakeAttio(people=[person], enrollments=[enrollment], companies=companies)
        globals()["_attio_client"] = lambda **k: fake_attio
        globals()["_provider"] = lambda env, **k: fake_provider
        globals()["_campaign_ids"] = lambda env: {up_sv["_campaign"]: "9000001"}
        try:
            buf = io.StringIO()
            with _ctx.redirect_stdout(buf), _ctx.redirect_stderr(buf):
                rc = cmd_unpush(argparse.Namespace(batch=None, lead=email, env="prod", fix=fix,
                                                   resume=resume, active_ok=active_ok, apply=True))
            return rc, buf.getvalue(), fake_provider, fake_attio
        finally:
            globals()["_attio_client"], globals()["_provider"] = real_attio_client2, real_provider2
            globals()["_campaign_ids"] = real_campaign_ids2

    rc_up1, out_up1, fp_up1, at_up1 = _up_run("Active")
    check("unpush (no --fix), outcome Active: deletes the lead and sets the "
          "enrollment Never sent, with an ended_date",
          (rc_up1, "stale@acmepm.com" in fp_up1._leads, at_up1.merges[0][2].get("outcome"),
           "ended_date" in at_up1.merges[0][2]),
          (0, False, account_state.NEVER_SENT_OUTCOME, True))

    rc_up2, out_up2, fp_up2, at_up2 = _up_run("Replied - positive")
    check("unpush (no --fix) refuses a lead whose outcome already implies a real "
          "send (the 'only leads with no SENT row' rule), and cmd_unpush exits "
          "non-zero rather than silently exit 0 on a REFUSED",
          (rc_up2, "stale@acmepm.com" in fp_up2._leads, "REFUSED" in out_up2),
          (2, True, True))

    rc_up3, out_up3, fp_up3, at_up3 = _up_run("Active", fix=True, resume=True,
                                              campaign_active=True)
    check("--fix --resume refuses an ACTIVE campaign when the lead was never "
          "read-back-paused (outcome is Active, not Paused)",
          rc_up3, 2)

    rc_up4, out_up4, fp_up4, at_up4 = _up_run("Paused", fix=True, resume=True,
                                              campaign_active=True)
    check("--fix --resume on a read-back-paused lead (outcome Paused) bypasses "
          "the ACTIVE refusal, rewrites the fields, resumes the lead, and sets "
          "the outcome back to Active",
          (rc_up4, ("resume", "9000001", "stale@acmepm.com") in fp_up4.calls,
           at_up4.merges[-1][2].get("outcome")),
          (0, True, "Active"))

    rc_up4b, out_up4b, fp_up4b, at_up4b = _up_run("Paused", fix=True, resume=False)
    check("--fix WITHOUT --resume on a read-back-paused lead (outcome Paused) refuses "
          "outright, rather than silently re-adding it live on Smartlead while Attio "
          "still reads Paused",
          (rc_up4b, "stale@acmepm.com" in fp_up4b._leads, "REFUSED" in out_up4b),
          (2, True, True))

    rc_up5, out_up5, fp_up5, at_up5 = _up_run("Active", campaign_active=True)
    check("unpush (no --fix) on an ACTIVE campaign refuses without --active-ok",
          rc_up5, 2)
    rc_up6, out_up6, fp_up6, at_up6 = _up_run("Active", campaign_active=True, active_ok=True)
    check("unpush (no --fix) on an ACTIVE campaign proceeds with --active-ok",
          rc_up6, 0)

    # The gap finding W5a's verifier caught: outcome alone ("Active") never
    # proves step 1 hasn't already sent. `--fix --active-ok` on a lead whose
    # Smartlead message history actually holds a SENT row must still refuse,
    # live-checked, not just the (no --fix) branch.
    rc_up7, out_up7, fp_up7, at_up7 = _up_run(
        "Active", fix=True, active_ok=True, sent_history=[{"type": "SENT"}])
    check("unpush --fix --active-ok still refuses when outcome reads 'Active' but "
          "Smartlead's own message history shows a SENT row (the outcome proxy alone "
          "would have missed this; --fix used to skip the check entirely)",
          (rc_up7, "stale@acmepm.com" in fp_up7._leads, "REFUSED" in out_up7),
          (2, True, True))
    rc_up8, out_up8, fp_up8, at_up8 = _up_run(
        "Active", fix=False, sent_history=[{"type": "SENT"}])
    check("unpush (no --fix) also refuses on a live SENT row, outcome Active",
          (rc_up8, "REFUSED" in out_up8), (2, True))

    # Verifier repro R4: `--fix --resume` on a lead OUR OWN read-back
    # paused (outcome Paused) still has a SENT row (step 1 already went
    # out before the pause was noticed, the "small send window" the
    # 2026-10-26 ruling accepts as a real possibility) -> the old code's
    # `resuming_paused` exemption skipped the SENT-row check entirely and
    # re-added the lead, restarting its sequence. It must now refuse,
    # live-checked, same as every other combination.
    rc_up4r, out_up4r, fp_up4r, at_up4r = _up_run(
        "Paused", fix=True, resume=True, campaign_active=True, sent_history=[{"type": "SENT"}])
    check("unpush --fix --resume (R4): a read-back-paused lead whose message "
          "history already holds a SENT row still refuses (the exemption used "
          "to skip this check for `resuming_paused`, and the re-add would have "
          "restarted an already-sent sequence)",
          (rc_up4r, "stale@acmepm.com" in fp_up4r._leads, "REFUSED" in out_up4r),
          (2, True, True))

    # Verifier repro R5: a read error on the live message-history call
    # (SmartleadError after retries, a 5xx, a network error, …) must
    # REFUSE, never fail open to "no SENT row found, safe to touch".
    class _RaisingHistoryProvider(_FakeProvider):
        def _request(self, method, path, params=None, body=None):
            if method == "GET" and path.endswith("/message-history"):
                raise RuntimeError("Smartlead 503 after 3 retries")
            return super()._request(method, path, params=params, body=body)

    raising_person = _fixture_person("up1", "stale@acmepm.com", send_vars=up_sv,
                                     review_email=up_review)
    raising_enrollment = _fixture_enrollment("enr1", "up1", smartlead_campaign_id="9000001",
                                             outcome="Active")
    raising_provider = _RaisingHistoryProvider()
    import dataclasses as _dc
    raising_provider._campaigns["9000001"] = _dc.replace(
        raising_provider._campaigns["9000001"], status="active")
    raising_provider.add_lead("9000001", {"email": "stale@acmepm.com",
                                          "custom_variables": {"subject_1": "old subj",
                                                               "email_1": "old body",
                                                               "email_2": "x", "email_3": "y"}})
    raising_attio = _FakeAttio(people=[raising_person], enrollments=[raising_enrollment])
    globals()["_attio_client"] = lambda **k: raising_attio
    globals()["_provider"] = lambda env, **k: raising_provider
    globals()["_campaign_ids"] = lambda env: {up_sv["_campaign"]: "9000001"}
    try:
        buf_r5 = io.StringIO()
        with _ctx.redirect_stdout(buf_r5), _ctx.redirect_stderr(buf_r5):
            rc_r5 = cmd_unpush(argparse.Namespace(batch=None, lead="stale@acmepm.com", env="prod",
                                                  fix=True, resume=False, active_ok=True, apply=True))
        out_r5 = buf_r5.getvalue()
        check("unpush --fix --active-ok (R5): a message-history read failure REFUSES "
              "rather than failing open to 'no SENT row' (the lead stays untouched)",
              (rc_r5, "stale@acmepm.com" in raising_provider._leads, "REFUSED" in out_r5),
              (2, True, True))
    finally:
        globals()["_attio_client"], globals()["_provider"] = real_attio_client2, real_provider2
        globals()["_campaign_ids"] = real_campaign_ids2

    # The --fix re-add payload carries first_name/last_name/company_name,
    # not just the 4 custom_variables (CONTEXT.md §3.14 "rewrites the 4
    # fields from Attio"; the original push's identity fields must survive
    # the repair's delete+re-add, same as `build_render_test_payload`).
    acme = {"id": {"record_id": "co1"}, "values": {"name": [{"value": "Acme PM"}]}}
    rc_up9, out_up9, fp_up9, at_up9 = _up_run(
        "Active", fix=True, first_name="Bob", last_name="Jones", company_id="co1",
        companies=[acme])
    check("unpush --fix's delete+re-add carries first_name/last_name/company_name "
          "through from Attio, not just email and the 4 custom_variables",
          (rc_up9, fp_up9._last_add_lead["first_name"], fp_up9._last_add_lead["last_name"],
           fp_up9._last_add_lead["company_name"]),
          (0, "Bob", "Jones", "Acme PM"))

    # ---- unpush --email --env dev (F15.9 dev leg): an e2e seed render-test
    # pushed has no Attio person (render-test refuses any address that IS
    # one), so this form reads the dev overlay entry it wrote instead.
    real_provider_dev, real_read_overlay = _provider, read_dev_overlay_entry

    def _up_dev_run(*, email="bob+e2e-d1-002@naironapp.com", fix=False, apply=True,
                   entry=None, provider=None, resume=False, active_ok=False):
        fp = provider if provider is not None else _FakeProvider()
        overlay_writes = []
        globals()["_provider"] = lambda env, **k: fp
        globals()["read_dev_overlay_entry"] = lambda e, **k: (
            entry if entry and e == entry.get("email") else None)
        globals()["write_dev_overlay_entry"] = lambda doc_entry, **k: overlay_writes.append(doc_entry)
        try:
            buf = io.StringIO()
            with _ctx.redirect_stdout(buf), _ctx.redirect_stderr(buf):
                rc = cmd_unpush(argparse.Namespace(
                    batch=None, lead=None, email=email, env="dev", fix=fix, resume=resume,
                    active_ok=active_ok, apply=apply))
            return rc, buf.getvalue(), fp, overlay_writes
        finally:
            globals()["_provider"], globals()["read_dev_overlay_entry"] = (
                real_provider_dev, real_read_overlay)
            globals()["write_dev_overlay_entry"] = real_overlay

    rc_d0, out_d0, _, _ = _up_dev_run(entry=None)
    check("unpush --email --env dev: no overlay entry for this address is a plain skip "
          "(never a REFUSED), exit 0",
          (rc_d0, "REFUSED" not in out_d0), (0, True))

    dev_sv = {"_hook_id": "H1", "_magnet_id": "24", "_config_version": "v1",
             "email_2": "dev e2", "email_3": "dev e3"}
    dev_review = "Subject: dev subj\n\ndev body line."
    dev_email = "bob+e2e-d1-002@naironapp.com"
    dev_entry = {"email": dev_email, "first_name": "E2E", "last_name": "Render",
                "company": "Acme PM", "send_vars": dev_sv, "review_email": dev_review,
                "enrollment": {"campaign_name": "dev-e2e/sales/unpush-check",
                              "smartlead_campaign_id": "9000003", "outcome": "Active"}}
    fp_dev = _FakeProvider()
    fp_dev.add_lead("9000003", {"email": dev_email,
                                "custom_variables": per_lead_vars(dev_review, dev_sv)})
    rc_d1, out_d1, fp_dev, ow_d1 = _up_dev_run(entry=dev_entry, provider=fp_dev)
    check("unpush --email --env dev (no --fix): removed, no Attio call needed",
          (rc_d1, dev_email in fp_dev._leads), (0, False))

    fp_dev.add_lead("9000003", {"email": dev_email,
                                "custom_variables": per_lead_vars(dev_review, dev_sv)})
    check("...re-pushed: the lead is back on the campaign", dev_email in fp_dev._leads, True)

    fp_dev._leads[dev_email]["custom_fields"]["email_2"] = "corrupted between push and fix"
    rc_d2, out_d2, fp_dev, ow_d2 = _up_dev_run(entry=dev_entry, provider=fp_dev, fix=True)
    check("unpush --email --env dev --fix: fixed, rewriting the 4 fields from the dev "
          "overlay's own send_vars/review_email (never Attio, which has no record for an "
          "e2e seed), and reads back equal",
          (rc_d2, fields_equal(per_lead_vars(dev_review, dev_sv),
                               fp_dev._leads[dev_email]["custom_fields"]),
           "fixed and read back equal" in out_d2),
          (0, {k: True for k in REQUIRED_VARS}, True))

    rc_d3, out_d3, _, _ = _up_dev_run(entry=dev_entry, provider=fp_dev,
                                      email="not-pushed@naironapp.com")
    check("unpush --email --env dev: an overlay entry for a DIFFERENT address than the "
          "one looked up is never matched (a plain skip, not a false fix)",
          (rc_d3, "no dev overlay entry, skipped" in out_d3), (0, True))

    # Verifier finding 6(b): `--email --env dev --fix --resume` used to
    # parse and accept `--resume` but never call `resume_lead` or print
    # '· resumed'. A read-back-paused overlay entry must now actually
    # resume, the same as the real `--lead`/Attio path.
    dev_entry_paused = {**dev_entry, "enrollment": {**dev_entry["enrollment"], "outcome": "Paused"}}
    fp_dev_r = _FakeProvider()
    fp_dev_r.add_lead("9000003", {"email": dev_email,
                                  "custom_variables": per_lead_vars(dev_review, dev_sv)})
    rc_d4, out_d4, fp_dev_r, ow_d4 = _up_dev_run(entry=dev_entry_paused, provider=fp_dev_r,
                                                fix=True, resume=True)
    check("unpush --email --env dev --fix --resume (6b): resumes for real "
          "(resume_lead called, '· resumed' printed, overlay outcome written back "
          "to Active)",
          (rc_d4, ("resume", "9000003", dev_email) in fp_dev_r.calls,
           "· resumed" in out_d4,
           ow_d4[-1]["enrollment"]["outcome"] if ow_d4 else None),
          (0, True, True, "Active"))

    # Verifier finding 6(b), the mirror: `--fix` alone (no --resume) on a
    # read-back-paused overlay entry still refuses outright, same as the
    # real `--lead`/Attio path (never silently re-adds it live while the
    # overlay still reads Paused).
    fp_dev_r2 = _FakeProvider()
    fp_dev_r2.add_lead("9000003", {"email": dev_email,
                                   "custom_variables": per_lead_vars(dev_review, dev_sv)})
    rc_d5, out_d5, fp_dev_r2, _ = _up_dev_run(entry=dev_entry_paused, provider=fp_dev_r2,
                                             fix=True, resume=False)
    check("unpush --email --env dev --fix (no --resume) on a Paused overlay entry refuses",
          (rc_d5, "REFUSED" in out_d5, dev_email in fp_dev_r2._leads),
          (2, True, True))

    # Verifier finding 6(a): `unpush --env dev --lead <e2e seed> --apply`
    # (the PRD's exact command shape) must fall through to the SAME
    # dev-overlay path `--email --env dev` uses, never a no-op "not an
    # Attio person, skipped" with the lead left live on the campaign.
    class _EmptyAttio:
        def query(self, *a, **k):
            return []

    fp_lead = _FakeProvider()
    fp_lead.add_lead("9000003", {"email": dev_email,
                                 "custom_variables": per_lead_vars(dev_review, dev_sv)})
    real_provider_lead, real_overlay_lead_r = _provider, read_dev_overlay_entry
    real_overlay_lead_w = write_dev_overlay_entry
    globals()["_provider"] = lambda env, **k: fp_lead
    globals()["read_dev_overlay_entry"] = lambda e, **k: (
        dev_entry if e == dev_entry.get("email") else None)
    globals()["write_dev_overlay_entry"] = lambda doc_entry, **k: None
    try:
        buf_lead = io.StringIO()
        with _ctx.redirect_stdout(buf_lead), _ctx.redirect_stderr(buf_lead):
            ok_lead = _unpush_one(argparse.Namespace(env="dev", fix=False, resume=False,
                                                     active_ok=False, apply=True),
                                  dev_email, fp_lead, _EmptyAttio(), {})
        out_lead = buf_lead.getvalue()
        check("_unpush_one (6a): `--lead` with `--env dev` on an e2e seed falls "
              "through to the dev-overlay path, never the old no-op "
              "'not an Attio person, skipped'",
              (ok_lead, "not an Attio person" in out_lead, dev_email in fp_lead._leads),
              (True, False, False))
    finally:
        globals()["_provider"], globals()["read_dev_overlay_entry"] = (
            real_provider_lead, real_overlay_lead_r)
        globals()["write_dev_overlay_entry"] = real_overlay_lead_w

    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m tools.ingest.sales_campaigns", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--selftest", action="store_true")
    sub = parser.add_subparsers(dest="cmd")

    r = sub.add_parser("rows")
    r.add_argument("--apply", action="store_true")

    s = sub.add_parser("status")
    s.add_argument("--to", choices=("Live", "Planning"), required=True)
    s.add_argument("--archive-legacy", action="store_true")
    s.add_argument("--apply", action="store_true")

    i = sub.add_parser("inspect")
    i.add_argument("--env", choices=("prod", "dev"), default="prod")
    i.add_argument("--legacy", action="store_true")
    i.add_argument("--lead", default=None)

    c = sub.add_parser("campaigns")
    c.add_argument("--env", choices=("prod", "dev"), required=True)
    c.add_argument("--apply", action="store_true")
    c.add_argument("--sender", default=None)

    rt = sub.add_parser("render-test")
    g = rt.add_mutually_exclusive_group(required=True)
    g.add_argument("--person", default=None)
    g.add_argument("--fixture", default=None)
    rt.add_argument("--to", required=True)
    rt.add_argument("--campaign", choices=("magnet", "render-check", "unpush-check", "readback-check"),
                    default="magnet")
    rt.add_argument("--allow-draft", action="store_true")
    rt.add_argument("--no-activate", action="store_true")
    rt.add_argument("--force-mismatch", action="store_true")
    rt.add_argument("--apply", action="store_true")

    rb = sub.add_parser("readback")
    gg = rb.add_mutually_exclusive_group(required=True)
    gg.add_argument("--email", default=None)
    gg.add_argument("--batch", default=None)
    rb.add_argument("--env", choices=("prod", "dev"), default="prod")

    u = sub.add_parser("unpush")
    u.add_argument("--batch", default=None)
    u.add_argument("--lead", default=None)
    u.add_argument("--email", default=None,
                   help="the dev-only form (F15.9): an e2e seed with no Attio person, "
                        "resolved through the dev overlay instead; needs --env dev")
    u.add_argument("--env", choices=("prod", "dev"), default="prod")
    u.add_argument("--fix", action="store_true")
    u.add_argument("--resume", action="store_true")
    u.add_argument("--active-ok", action="store_true")
    u.add_argument("--apply", action="store_true")

    a = sub.add_parser("activate")
    a.add_argument("--env", choices=("prod", "dev"), required=True)
    a.add_argument("--batch", action="append", default=[])
    a.add_argument("--campaign-id", default=None,
                   help="the live negative test: a direct id, resolved before any batch "
                        "or READBACK work (CONTEXT.md §3.14)")
    a.add_argument("--apply", action="store_true")

    sm = sub.add_parser("set-magnet")
    sm.add_argument("--person", required=True)
    sm.add_argument("--magnet", required=True)
    sm.add_argument("--hook", default=None)
    sm.add_argument("--apply", action="store_true")

    cn = sub.add_parser("canary")
    # CONTEXT.md §3.14 "canary": the frozen CLI is `--stage s2` only --
    # stage 1/3 run the exerciser (`exercise-plan --stage s1|s3`) instead.
    cn.add_argument("--stage", choices=("s2",), required=True)
    cn.add_argument("--magnet", required=True)
    cn.add_argument("--level", choices=("L1", "L2", "L3", "L4"), required=True)
    cn.add_argument("--hook", default=None)
    cn.add_argument("--apply", action="store_true")

    cc = sub.add_parser("canary-clean")
    cc.add_argument("--apply", action="store_true")

    ep = sub.add_parser("exercise-plan")
    ep.add_argument("--stage", choices=("s1", "s3"), required=True)
    ep.add_argument("--apply", action="store_true")

    args = parser.parse_args(argv)
    if args.selftest:
        failures = selftest()
        if failures:
            print(f"{len(failures)} FAILURE(S)")
            for f in failures:
                print(f"- {f}")
            return 1
        print("sales_campaigns selftest: all checks passed")
        return 0

    if not args.cmd:
        parser.print_help()
        return 1

    return {
        "rows": cmd_rows, "status": cmd_status, "inspect": cmd_inspect,
        "campaigns": cmd_campaigns, "render-test": cmd_render_test,
        "readback": cmd_readback, "unpush": cmd_unpush, "activate": cmd_activate,
        "set-magnet": cmd_set_magnet, "canary": cmd_canary, "canary-clean": cmd_canary_clean,
        "exercise-plan": cmd_exercise_plan,
    }[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
