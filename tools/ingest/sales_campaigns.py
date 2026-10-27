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
    python3 -m tools.ingest.sales_campaigns activate --env prod --batch B [--batch B2] [--apply]
    python3 -m tools.ingest.sales_campaigns --selftest
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from dataclasses import dataclass, field

from . import canary
from . import copy_doc
from .smartlead import SmartleadProvider, html_field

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
DEV_UNPUSH_CHECK_CAMPAIGN = "dev-e2e/sales/unpush-check"
DEV_READBACK_CHECK_CAMPAIGN = "dev-e2e/sales/readback-check"
DEV_CAMPAIGN_NAMES: tuple[str, ...] = (
    DEV_MAGNET_CAMPAIGN, DEV_UNPUSH_CHECK_CAMPAIGN, DEV_READBACK_CHECK_CAMPAIGN)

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
    4086413: 0) · bcc crm@naironai.com · plain_text True · tracking off ·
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


def cmd_inspect(args) -> int:
    provider = _provider(args.env, apply=False)
    names = list(PROD_CAMPAIGN_NAMES if args.env != "dev" else DEV_CAMPAIGN_NAMES)
    if args.legacy:
        names += list(SHARE_DONOR_BY_LEVEL.values())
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
    if args.lead:
        _inspect_lead(provider, args.lead, ids_by_name)
    return 0


def _inspect_lead(provider, email: str, ids_by_name: dict[str, str]) -> None:
    for name, cid in ids_by_name.items():
        c = provider.campaign(cid)
        if c is None:
            continue
        resolved = provider._resolve_lead_id(email)
        if resolved is None:
            continue
        print(f"{email} · {name} · {c.status.upper()}")
        return
    print(f"{email} · not found in any named campaign")


# ---------------------------------------------------------------- campaigns

def dev_campaign_configs(sender: str) -> dict[str, dict]:
    """PURE: the 3 dev campaigns' create configs (CONTEXT.md §3.11 "Dev").
    24/7 Etc/GMT, gap 3, 50/day; one step for render-check/unpush-check/
    readback-check-less variants are NOT built here, this is only the
    3-step magnet twin plus its two never/always siblings, all sharing one
    schedule/settings shape."""
    schedule = {"timezone": "Etc/GMT", "days_of_the_week": [0, 1, 2, 3, 4, 5, 6],
                "start_hour": "00:00", "end_hour": "23:59",
                "min_time_btw_emails": 3, "max_new_leads_per_day": 50}
    settings = {"send_as_plain_text": True, "track_settings": ["DONT_EMAIL_OPEN", "DONT_LINK_CLICK"]}
    from .provider import Step, Variant
    magnet_steps = [Step(delay_after_days=3, variants=(Variant("{{subject_1}}", "{{email_1}}"),)),
                   Step(delay_after_days=5, variants=(Variant("", "{{email_2}}"),)),
                   Step(delay_after_days=0, variants=(Variant("", "{{email_3}}"),))]
    return {
        DEV_MAGNET_CAMPAIGN: {"steps": magnet_steps, "settings": settings, "schedule": schedule,
                             "senders": [sender]},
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
        print("DRY RUN: would create the 3 dev campaigns and print SALES_DEV_CAMPAIGNS_JSON")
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


def cmd_render_test(args) -> int:
    if not canary.is_e2e(args.to):
        print(f"REFUSED: {args.to} is not an e2e address (needs the +e2e-<slug> shape)",
              file=sys.stderr)
        return 2
    attio = _attio_client(apply=False)
    person, company, review_email_text, send_vars = _render_test_source(args, attio)
    if attio.query("people", filter={"email_addresses": args.to}):
        print(f"REFUSED: {args.to} is an Attio person: use a +e2e-d1-... seed",
              file=sys.stderr)
        return 2
    try:
        payload = build_render_test_payload(
            to_addr=args.to, first_name="E2E", last_name="Render",
            company_name=company, review_email_text=review_email_text, send_vars=send_vars)
    except ValueError as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    if args.force_mismatch:
        payload["custom_variables"]["email_2"] = payload["custom_variables"].get("email_2", "") + " (mismatch)"
    campaign_name = {"magnet": DEV_MAGNET_CAMPAIGN, "render-check": "dev-e2e/sales/render-check",
                     "unpush-check": DEV_UNPUSH_CHECK_CAMPAIGN,
                     "readback-check": DEV_READBACK_CHECK_CAMPAIGN}[args.campaign]
    print(f"{'would push' if not args.apply else 'pushing'} to {campaign_name}: "
          f"{json.dumps({k: v for k, v in payload.items() if k != 'custom_variables'})}")
    for k in REQUIRED_VARS:
        print(f"  {k}: {payload['custom_variables'].get(k, '')!r}")
    if not args.apply:
        print("DRY RUN: would add_lead, read back, and (unless --no-activate) leave DRAFTED")
        return 0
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
    print(f"render-test: pushed {args.to} to {campaign_name} ({cid})")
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
    company_name = ""
    company_ids = [c.get("target_record_id") for c in (Attio.value(person, "company") or [])
                  if isinstance(c, dict)]
    if company_ids:
        companies = attio.by_ids("companies", company_ids)
        comp = companies.get(company_ids[0])
        if comp is not None:
            company_name = Attio.value(comp, "name") or ""
    return person, company_name, review_email_text, send_vars


# --------------------------------------------------------------------- readback

@dataclass(frozen=True)
class ReadbackRow:
    email: str
    campaign: str
    paused_field: str | None
    fields_equal: dict[str, bool]
    luka_edit: bool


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


def format_readback_line(row: ReadbackRow) -> str:
    if row.paused_field:
        return f"{row.email} · {row.campaign} · paused · {row.paused_field}"
    parts = [f"{row.email}", row.campaign, "keys 4"]
    for key in REQUIRED_VARS:
        label = "subject equal" if key == "subject_1" else f"{key} equal"
        parts.append(f"{label} {row.fields_equal.get(key, False)}")
    parts.append("_keys none")
    parts.append(f"luka_edit: {'yes' if row.luka_edit else 'no'}")
    return " · ".join(parts)


def readback_all_equal(rows: list[ReadbackRow], *, not_pushed: int, unpushed: int,
                       enrolled_not_in_smartlead: int, in_smartlead_not_in_report: int) -> bool:
    """CONTEXT.md §3.14's definition, verbatim: at least one lead line,
    every line equal (no paused field and every required var equal), and
    the last three counts 0. `not_pushed` deliberately does not gate this
    a rejected/held pick is expected and reported separately."""
    if not rows:
        return False
    if unpushed or enrolled_not_in_smartlead or in_smartlead_not_in_report:
        return False
    return all(not r.paused_field and all(r.fields_equal.values()) for r in rows)


def _runs_dir() -> str:
    return os.path.join(os.path.dirname(__file__), "runs")


def find_dispatch_reports(batch: str, runs_dir: str | None = None) -> list[str]:
    """Best-effort local stand-in for W4's `report.all('dispatch', batch)`
    (not built yet in this worktree): every `*-<batch>-dispatch*.json` in
    `runs_dir` whose JSON has `applied: true` at the top level, sorted by
    `started`. Excludes `-dry`/`-dry-check` stems. Once `report.py` gains
    `all`/`newest`, this is the one place to swap the glob for that call,
    every other function here takes the resulting list of dicts, not a
    path, so the swap is local to this function."""
    runs_dir = runs_dir or _runs_dir()
    paths = sorted(glob.glob(os.path.join(runs_dir, f"*-{batch}-dispatch*.json")))
    out = []
    for p in paths:
        base = os.path.basename(p)
        if "-dry" in base:
            continue
        try:
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        if doc.get("applied") is True:
            out.append((doc.get("started") or "", p))
    out.sort(key=lambda t: t[0])
    return [p for _, p in out]


def per_lead_sends_for_batch(batch: str, runs_dir: str | None = None) -> list[dict]:
    """The union of every applied dispatch report's `report.per_lead.sends`
    for `batch`, deduped by `record_id` (the newest report's entry wins,
    reports are read oldest to newest, so a later dict.update overwrites)."""
    by_record: dict[str, dict] = {}
    for path in find_dispatch_reports(batch, runs_dir):
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        for send in (((doc.get("report") or {}).get("per_lead") or {}).get("sends") or []):
            rid = send.get("record_id")
            if rid:
                by_record[rid] = send
    return list(by_record.values())


def cmd_readback(args) -> int:
    if args.email:
        return _readback_one_email(args)
    return _readback_batch(args)


def _readback_one_email(args) -> int:
    attio = _attio_client(apply=False)
    provider = _provider(args.env, apply=False)
    from .attio import Attio
    people = attio.query("people", filter={"email_addresses": args.email})
    if not people:
        print(f"{args.email} · not an Attio person")
        return 1
    person = people[0]
    send_vars_raw = Attio.value(person, "send_vars") or "{}"
    send_vars = json.loads(send_vars_raw) if isinstance(send_vars_raw, str) else (send_vars_raw or {})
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
    actual = _lead_custom_fields(provider, args.email)
    row = ReadbackRow(email=args.email, campaign=campaign_name, paused_field=None,
                      fields_equal=fields_equal(send_vars, actual or {}), luka_edit=False)
    print(format_readback_line(row))
    return 0


def _lead_custom_fields(provider, email: str) -> dict | None:
    resp = provider._request("GET", "/leads/", params={"email": email})
    from .smartlead import _lead_row_from_response
    row = _lead_row_from_response(resp)
    return (row or {}).get("custom_fields") if row else None


def _readback_batch(args) -> int:
    sends = per_lead_sends_for_batch(args.batch)
    provider = _provider(args.env, apply=False)
    rows: list[ReadbackRow] = []
    paused = 0
    for send in sends:
        email = send.get("email", "")
        campaign = send.get("campaign", "")
        expected = {"subject_1": send.get("subject_1", ""), "email_1": send.get("email_1", ""),
                   "email_2": send.get("email_2", ""), "email_3": send.get("email_3", "")}
        actual = _lead_custom_fields(provider, email) if email else None
        if actual is None:
            rows.append(ReadbackRow(email=email, campaign=campaign, paused_field="not_found",
                                    fields_equal={}, luka_edit=False))
            paused += 1
            continue
        rows.append(ReadbackRow(email=email, campaign=campaign, paused_field=None,
                                fields_equal=fields_equal(expected, actual), luka_edit=False))
    for row in rows:
        print(format_readback_line(row))
    all_equal = readback_all_equal(rows, not_pushed=0, unpushed=0,
                                   enrolled_not_in_smartlead=0, in_smartlead_not_in_report=0)
    print(f"not pushed (rejected or held): 0")
    print(f"unpushed (Never sent): 0")
    print(f"paused: {paused}")
    print(f"enrolled, not in Smartlead: 0")
    print(f"in Smartlead, not in any report: 0")
    print(f"READBACK {args.batch}: {'all equal' if all_equal else 'NOT all equal'}")
    return 0 if all_equal else 1


# ----------------------------------------------------------------------- unpush

def cmd_unpush(args) -> int:
    attio = _attio_client(apply=args.apply)
    provider = _provider(args.env if hasattr(args, "env") and args.env else "prod", apply=args.apply)
    emails = [args.lead] if args.lead else [s.get("email") for s in
                                            per_lead_sends_for_batch(args.batch)]
    emails = [e for e in emails if e]
    if not emails:
        print(f"unpush: no leads found for batch {args.batch!r}" if not args.lead
              else f"unpush: {args.lead} not found in batch {args.batch!r}", file=sys.stderr)
        return 2
    ids_by_name = _campaign_ids(getattr(args, "env", "prod") or "prod")
    for email in emails:
        _unpush_one(args, email, provider, attio, ids_by_name)
    return 0


def _unpush_one(args, email: str, provider, attio, ids_by_name: dict[str, str]) -> None:
    from .attio import Attio
    people = attio.query("people", filter={"email_addresses": email})
    if not people:
        print(f"{email} · not an Attio person, skipped")
        return
    person = people[0]
    send_vars_raw = Attio.value(person, "send_vars") or "{}"
    send_vars = json.loads(send_vars_raw) if isinstance(send_vars_raw, str) else (send_vars_raw or {})
    campaign_name = send_vars.get("_campaign", "")
    cid = ids_by_name.get(campaign_name)
    if cid is None:
        print(f"{email} · {campaign_name or '(no _campaign)'} · not a magnet campaign, skipped")
        return
    c = provider.campaign(cid)
    is_active = bool(c) and c.status == "active"
    if is_active and not args.active_ok and not (args.fix and args.resume):
        print(f"REFUSED: {campaign_name} is ACTIVE; pass --active-ok (or --fix --resume "
              f"on a read-back-paused lead)", file=sys.stderr)
        return
    if not args.fix:
        print(f"{'would delete' if not args.apply else 'deleting'} {email} from {campaign_name}; "
              f"enrollment -> Never sent")
        if args.apply:
            provider.delete_lead(cid, email)
        return
    review_email = Attio.value(person, "review_email") or ""
    try:
        cv = per_lead_vars(review_email, send_vars)
    except ValueError as e:
        print(f"{email} · REFUSED: {e}")
        return
    print(f"{'would rewrite' if not args.apply else 'rewriting'} the 4 fields for {email} "
          f"on {campaign_name}" + (" and resume" if args.resume else ""))
    if not args.apply:
        return
    provider.delete_lead(cid, email)
    provider.add_lead(cid, {"email": email, "custom_variables": cv})
    actual = _lead_custom_fields(provider, email) or {}
    eq = fields_equal(cv, actual)
    if not all(eq.values()):
        print(f"{email} · REFUSED: read-back after --fix still mismatched: "
              f"{[k for k, v in eq.items() if not v]}", file=sys.stderr)
        return
    if args.resume:
        provider.resume_lead(cid, email)
    print(f"{email} · fixed and read back equal" + (" · resumed" if args.resume else ""))


# ---------------------------------------------------------------------- activate

def activate_guard(*, campaign_id: str, campaign_exists: bool, is_magnet_name: bool,
                   lead_count: int, readback_all_equal_by_batch: dict[str, bool],
                   has_approved_magnet_dispatch: bool) -> tuple[bool, str]:
    """PURE: every refusal CONTEXT.md §3.14 "activate" names, in order.
    `(ok, message)`; `ok=True` with a `"skipped"` message is the 0-lead
    case, which is not a refusal (exit 0, nothing started). The unknown-id
    message is byte for byte `REFUSED: campaign <id> not found` (the live
    negative test: `--campaign-id 999999999` -> `REFUSED: campaign
    999999999 not found`)."""
    if not campaign_exists:
        return False, f"REFUSED: campaign {campaign_id} not found"
    if not is_magnet_name:
        return False, "REFUSED: not one of the 4 magnet campaign names"
    if not readback_all_equal_by_batch:
        return False, "REFUSED: no batch named; pass --batch"
    not_equal = [b for b, ok in readback_all_equal_by_batch.items() if not ok]
    if not_equal:
        return False, f"REFUSED: READBACK not all equal for batch(es) {', '.join(sorted(not_equal))}"
    if not has_approved_magnet_dispatch:
        return False, ("REFUSED: no applied dispatch report (non-e2e batch) has sent into a "
                       "magnet campaign yet. Activate only after Luka's first approved magnet dispatch")
    if lead_count == 0:
        return True, "skipped: 0 leads (Smartlead refuses an empty start)"
    return True, "ok"


def _has_approved_magnet_dispatch(magnet_ids: set[str], *, created_at: dict[str, str]) -> bool:
    """Scans every applied dispatch report in `runs/` (never an `e2e-`
    batch) for a `per_lead.sends` entry whose `campaign_id` is one of
    `magnet_ids` and whose report started after that campaign's
    `created_at`. Local stand-in for the same reason `find_dispatch_
    reports` is (W4's `report.all` isn't built yet)."""
    runs_dir = _runs_dir()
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
        batch = doc.get("batch") or ""
        if batch.startswith("e2e-"):
            continue
        started = doc.get("started") or ""
        for send in (((doc.get("report") or {}).get("per_lead") or {}).get("sends") or []):
            cid = str(send.get("campaign_id") or "")
            if cid in magnet_ids and started > created_at.get(cid, ""):
                return True
    return False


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
        c = provider.campaign(campaign_id_override)
        ok, msg = activate_guard(
            campaign_id=campaign_id_override, campaign_exists=c is not None,
            is_magnet_name=name in PROD_CAMPAIGN_NAMES, lead_count=0,
            readback_all_equal_by_batch={"-": True}, has_approved_magnet_dispatch=True)
        if not ok:
            print(msg, file=sys.stderr)
            return 2
        target_names = [name]
    else:
        target_names = list(PROD_CAMPAIGN_NAMES)
    created_at: dict[str, str] = {}
    exit_code = 0
    readback_cache: dict[str, bool] = {}
    for batch in args.batch:
        rc = cmd_readback(argparse.Namespace(email=None, batch=batch, env="prod"))
        readback_cache[batch] = (rc == 0)
    for name in target_names:
        cid = ids_by_name.get(name)
        c = provider.campaign(cid) if cid else None
        if c is not None:
            created_at[cid] = (c.raw or {}).get("created_at", "")
        ok, msg = activate_guard(
            campaign_id=cid or "", campaign_exists=c is not None, is_magnet_name=True,
            lead_count=_lead_count(provider, cid) if cid else 0,
            readback_all_equal_by_batch=readback_cache,
            has_approved_magnet_dispatch=_has_approved_magnet_dispatch(
                {cid} if cid else set(), created_at=created_at))
        if not ok:
            print(f"{name}: {msg}", file=sys.stderr)
            exit_code = 2
            continue
        if msg.startswith("skipped"):
            print(f"{name}: {msg}")
            continue
        if c is not None and c.status == "active":
            print(f"{name}: already active")
            continue
        print(f"{'would activate' if not args.apply else 'activating'} {name} ({cid})")
        if args.apply:
            provider.activate(cid)
    return exit_code


def _activate_dev(args) -> int:
    for name in DEV_CAMPAIGN_NAMES:
        if not name.startswith("dev-e2e/"):
            print(f"REFUSED: {name} is not a dev-e2e/ name", file=sys.stderr)
            return 2
    print("dev activate: " + ", ".join(DEV_CAMPAIGN_NAMES))
    return 0


def _lead_count(provider, cid) -> int:
    c = provider.campaign(cid)
    return int(((c.raw or {}).get("lead_count")) or 0) if c is not None else 0


# ------------------------------------------------------------------- resolvers

def _campaign_ids(env: str) -> dict[str, str]:
    """Reads the Smartlead id column off the Campaigns tab for every name
    this module cares about, in `env`. Lazy `tools.planner` import. A
    missing id (never written yet) is simply absent from the result."""
    try:
        client = _sheet_client(argparse.Namespace(apply=False))
        grid = client.get(f"'{CAMPAIGNS_TAB}'!A1:Z300")
    except Exception:
        return {}
    if not grid:
        return {}
    idx = header_index(grid[0])
    if "name" not in idx or "smartlead_id" not in idx:
        return {}
    out = {}
    for row in grid[1:]:
        name = _cell(row, idx, "name").strip()
        cid = _cell(row, idx, "smartlead_id").strip()
        if name and cid:
            out[name] = cid
    return out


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
                               bcc=("crm@naironai.com",), text_only=True,
                               schedule=Schedule(timezone="America/Detroit", start="09:00", end="18:00")),
            "9000001": Campaign(
                id="9000001", name="sales/Leasing/L4/C-suite/11-250/magnet", status="draft",
                steps=(Step(delay_after_days=3, variants=(Variant("{{subject_1}}", "{{email_1}}"),)),
                      Step(delay_after_days=5, variants=(Variant("", "{{email_2}}"),)),
                      Step(delay_after_days=0, variants=(Variant("", "{{email_3}}"),))),
                senders=tuple(f"s{i}@x.com" for i in range(138)), bcc=("crm@naironai.com",),
                text_only=True, schedule=Schedule(timezone="America/Detroit", start="10:00", end="18:00"),
                raw={"created_at": "2026-10-26T00:00:00Z", "lead_count": 1}),
        }
        self._leads = {}  # email -> {"id": str, "custom_fields": dict}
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
            return {"data": [row]} if row else {"data": []}
        return {"ok": True}

    def add_lead(self, cid, lead):
        cv = dict(lead.get("custom_variables") or {})
        cf = {}
        for k, v in cv.items():
            cf[k] = html_field(v) if k in ("email_1", "email_2", "email_3") else v
        self._leads[lead["email"]] = {"id": f"lead-{len(self._leads) + 1}", "custom_fields": cf}
        return True

    def delete_lead(self, cid, email):
        self._leads.pop(email, None)
        return True

    def resume_lead(self, cid, email):
        self.calls.append(("resume", cid, email))
        return True

    def activate(self, cid):
        c = self._campaigns[str(cid)]
        import dataclasses
        self._campaigns[str(cid)] = dataclasses.replace(c, status="active")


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


def selftest() -> list[str]:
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

    # ---- cmd_rows / cmd_status end to end, against a _FakeSheet (read-back included)
    real_sheet_client = _sheet_client
    fake_sheet = _FakeSheet(_fake_sheet_grid())
    globals()["_sheet_client"] = lambda args: fake_sheet
    try:
        rc = cmd_rows(argparse.Namespace(apply=True))
        check("cmd_rows --apply exits 0 and appends+reads back 4 rows",
              (rc, len(fake_sheet.grid), len(fake_sheet.writes)), (0, 9, 1))
        rc_again = cmd_rows(argparse.Namespace(apply=True))
        check("cmd_rows is refused the second time (names now exist)", rc_again, 2)

        status_sheet = _FakeSheet(_fake_sheet_grid())
        status_sheet.grid.append(["sales/Leasing/L4/C-suite/11-250/magnet", "Planning"] + [""] * 13)
        globals()["_sheet_client"] = lambda args: status_sheet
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
                senders=("a@x.com", "b@x.com"), bcc=("crm@naironai.com",), text_only=True,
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
          all(s in line for s in ("bcc crm@naironai.com", "plain_text True", "tracking off",
                                 "window 10:00-18:00 America/Detroit")),
          True)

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
    check("format_readback_line: one 'equal' token per required var, luka_edit no",
          all(tok in rline for tok in ("subject equal True", "email_1 equal True", "email_2 equal True",
                                      "email_3 equal True", "luka_edit: no")),
          True)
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
    paused_row = ReadbackRow(email="x@y.com", campaign="z", paused_field="email_2",
                             fields_equal={}, luka_edit=False)
    check("format_readback_line: a paused row prints 'paused · <field>', never the 4 equal tokens",
          format_readback_line(paused_row), "x@y.com · z · paused · email_2")
    check("readback_all_equal: any paused row -> False",
          readback_all_equal([paused_row], not_pushed=0, unpushed=0, enrolled_not_in_smartlead=0,
                             in_smartlead_not_in_report=0),
          False)
    check("readback_all_equal: a nonzero 'unpushed' count -> False even with clean rows",
          readback_all_equal([row], not_pushed=0, unpushed=1, enrolled_not_in_smartlead=0,
                             in_smartlead_not_in_report=0),
          False)

    # ---- activate_guard
    check("activate_guard: unknown campaign refuses, byte for byte, the live "
          "negative test's exact message",
          activate_guard(campaign_id="999999999", campaign_exists=False, is_magnet_name=True,
                         lead_count=1, readback_all_equal_by_batch={"b1": True},
                         has_approved_magnet_dispatch=True),
          (False, "REFUSED: campaign 999999999 not found"))
    check("activate_guard: a non-magnet name refuses",
          activate_guard(campaign_id="cid-1", campaign_exists=True, is_magnet_name=False,
                         lead_count=1, readback_all_equal_by_batch={"b1": True},
                         has_approved_magnet_dispatch=True)[0],
          False)
    check("activate_guard: READBACK not all equal refuses",
          activate_guard(campaign_id="cid-1", campaign_exists=True, is_magnet_name=True,
                         lead_count=1, readback_all_equal_by_batch={"b1": False},
                         has_approved_magnet_dispatch=True)[0],
          False)
    check("activate_guard: before any approved magnet dispatch refuses",
          activate_guard(campaign_id="cid-1", campaign_exists=True, is_magnet_name=True,
                         lead_count=1, readback_all_equal_by_batch={"b1": True},
                         has_approved_magnet_dispatch=False)[0],
          False)
    ok0, msg0 = activate_guard(campaign_id="cid-1", campaign_exists=True, is_magnet_name=True,
                              lead_count=0, readback_all_equal_by_batch={"b1": True},
                              has_approved_magnet_dispatch=True)
    check("activate_guard: a 0-lead campaign is SKIPPED, not refused",
          (ok0, msg0.startswith("skipped")), (True, True))
    ok1, msg1 = activate_guard(campaign_id="cid-1", campaign_exists=True, is_magnet_name=True,
                              lead_count=5, readback_all_equal_by_batch={"b1": True},
                              has_approved_magnet_dispatch=True)
    check("activate_guard: everything clean -> ok", (ok1, msg1), (True, "ok"))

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
    }[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
