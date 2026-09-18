"""
tools/ingest/fleet.py — WP13's fleet CLI: connect, warm, bcc, report,
oauth-status (context/process/10-smartlead-migration.md §4).

Sits directly on the fleet-only `SmartleadProvider` methods — the SMTP/IMAP
mailbox writer, the warmup config/read pair, and the BCC writer — none of
these are on the shared `SendingProvider` Protocol, so this module imports
`SmartleadProvider` directly rather than going through `provider.get()`.
This is a Smartlead-only tool by design, matching `instantly_setup.py`'s own
posture of never creating mailboxes itself.

Three hard rules, all with a fixture test in `test_fleet.py`:

1. **OAuth mailboxes are connected by hand in the Smartlead UI** (Luka,
   decisions.md 2026-09-16 05:30) — the OAuth-mailbox-creation provider
   method is never called from here; `oauth-status` only ever counts and
   lists what's still missing.
2. **No campaign is ever turned on and no lead is ever pushed.** The
   campaign-activation call and the lead-push call never appear in this
   module — that is WP15's job alone.
3. **A credentials value never reaches a report, a print, or stderr.** Only
   the email address does; `safe_row` is the one shape allowed near either.
   Vendor error text is the opposite: kept VERBATIM, never paraphrased.

Dry run is the default everywhere; `--apply` is the only thing that writes.
`report` and `oauth-status` take no `--apply` and issue only GETs.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

from .ledger import Ledger
from .provider import Account
from .reasons import FLEET_FLAGS, FLEET_REASONS
from .report import now_iso, write_report
from .smartlead import SmartleadProvider

TOOL = "ingest"
DEFAULT_CSV = "tools/ingest/fleet_credentials.csv"
DEFAULT_CONFIG = "tools/ingest/fleet_config.json"
DEFAULT_OAUTH_EXPECTED = "tools/ingest/fleet_oauth_expected.json"

CREDENTIAL_COLUMNS = ("email", "first_name", "last_name",
                      "smtp_host", "smtp_port", "smtp_user", "smtp_password",
                      "imap_host", "imap_port", "imap_user", "imap_password")
# `signature` is optional, not required: a blank cell means "not provided
# yet", which `smartlead_pool` now catches (`pool:no_signature`) rather than
# silently connecting a mailbox with no sign-off — the CSV rewards the
# operator for filling it in, it never blocks a connect for lacking it.
OPTIONAL_COLUMNS = ("daily_limit", "signature")
# `password` is the name the credentials_body() OUTPUT carries the SMTP/IMAP
# secret under (Smartlead's own field, see credentials_body's docstring);
# `smtp_password`/`imap_password` are the CSV's own column names, still
# present on a raw row from `read_credentials`. `safe_row` redacts by key
# name alone, so both shapes stay covered whichever one it's handed.
SECRET_COLUMNS = ("smtp_password", "imap_password", "password")

# Same literal `dispatch.REQUIRED_BCC` already uses, kept as its own
# constant here rather than imported — `dispatch.py` pulls in Attio and the
# whole preflight stack, and this module has nothing to do with either.
REQUIRED_BCC = "crm@naironai.com"

# Design §4.2's proposal, "a proposal, not fixed in code" — `load_config`
# layers whatever `fleet_config.json` overrides on top of these. The four
# keys are exactly `smartlead._ALLOWED_WARMUP_FIELDS`; `set_warmup` raises
# on anything else, so a `fleet_config.json` typo fails loudly, not silently.
#
# `daily_rampup: 2` — an INTEGER ("daily increase in warmup email count"),
# not the `True` this dict carried until the 2026-09-17 pilot
# `connect --apply` run 400'd 13/13 mailboxes on `"warmup_enabled" is
# required` (context/research/smartlead-mailbox-connect-2026-09-17.md line
# 79 had already flagged the boolean as suspect against the API doc's own
# integer example). Confirmed against api.smartlead.ai/api-reference/
# email-accounts/add-smtp's request-body reference and its own
# `daily_rampup: 2` example on `POST /email-accounts/save` — this same
# dict is sent on the CREATE call now (`credentials_body`), not only on
# `fleet warm`'s `set_warmup`, because the live 400 proved Smartlead does
# NOT default `warmup_enabled` to `false` when it's omitted from `save`,
# despite what this file's history previously assumed from readme.io.
DEFAULT_WARMUP_CONFIG = {
    "warmup_enabled": True,
    "daily_rampup": 5,  # Smartlead warmup endpoint floor (400 below 5)
    "total_warmup_per_day": 20,
    "reply_rate_percentage": 30,
}

# ─────────────────────────────────────────────────────── WPL4 unit B: LinkedIn seats
# `context/process/decisions.md` 2026-09-16 18:16 ("Seats" / "Rate: 40
# requests per seat per day"). Two seats, Luka's and Mahan's, both connected
# before any go; the per-seat request rate is Luka's own call, not
# HeyReach's — HeyReach's actual hard cap is 200 connection requests per
# seat per WEEK, and its own warm-account recommendation is 25/day
# (research: context/research/heyreach-api-2026-09-16.md §7). Luka accepted
# the risk of running two cold seats at 40/day.
MIN_LINKEDIN_SEATS = 2
LINKEDIN_DAILY_LIMIT_PER_SEAT = 40


def _repo_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _resolve(path: str) -> str:
    return path if os.path.isabs(path) else os.path.join(_repo_root(), path)


# ══════════════════════════════════════════════════════════════ pure helpers

def load_config(path: str | None = None) -> dict:
    """`{"warmup": {...four fields...}, "bcc": [...], "pool": {...},
    "schedule": {...}, "platforms": {...}}` — `bcc` is a LIST, the exact
    shape `set_account_bcc(email, bcc)` wants, so callers never re-wrap it. A
    missing file (Jay hasn't handed over a tuned one, or none is checked in
    yet) is not an error — it's the expected state today — and falls back
    whole to DEFAULT_WARMUP_CONFIG / `[REQUIRED_BCC]` / empty `pool`/
    `schedule`/`platforms` dicts (their own callers, `instantly_setup.
    active_pool` and `desired_schedule_smartlead`, already default every
    field they read off an empty dict). A present file only OVERRIDES the
    keys it names; it never has to repeat every default. `pool`,
    `schedule` and `platforms` are passed through VERBATIM, unlike
    `warmup` — this function has no opinion on their shape, it only
    carries whatever `fleet_config.json` says to whichever caller reads
    `config['pool']`/`config['schedule']`/`config['platforms']`.
    `platforms` is the per-platform (`google`/`microsoft`) pool-admission
    threshold and daily-limit ramp curve — `platform_of`/`smartlead_pool`/
    `ramp_limit`/`cmd_limits` all read it; a platform absent from this
    dict (today, `other`) has no ramp curve at all."""
    path = _resolve(path or DEFAULT_CONFIG)
    data: dict = {}
    if os.path.exists(path):
        with open(path) as f:
            data = json.load(f) or {}
    warmup = dict(DEFAULT_WARMUP_CONFIG)
    warmup.update(data.get("warmup") or {})
    bcc = data.get("bcc")
    if isinstance(bcc, str):
        bcc = [bcc]
    if not isinstance(bcc, list) or not bcc:
        bcc = [REQUIRED_BCC]
    pool = dict(data.get("pool") or {})
    schedule = dict(data.get("schedule") or {})
    platforms = {k: dict(v) for k, v in (data.get("platforms") or {}).items()
                if k != "_comment" and isinstance(v, dict)}
    return {"warmup": warmup, "bcc": bcc, "pool": pool, "schedule": schedule,
           "platforms": platforms}


def read_credentials(path: str) -> tuple[list[dict], list[str]]:
    """`(rows, header_problems)`. `csv.DictReader` with an explicit
    fieldnames check — NEVER `csv.Sniffer` (e2e-tests.md §6: Sniffer turned
    2,000 rows into 2,374). A header missing any `CREDENTIAL_COLUMNS` name
    returns that name in `header_problems` and zero rows — a malformed
    header is a reason to read nothing, not to guess column order."""
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        missing = [c for c in CREDENTIAL_COLUMNS if c not in fieldnames]
        if missing:
            return [], missing
        rows = [dict(row) for row in reader]
    return rows, []


def imap_mismatch(row: dict) -> bool:
    """PURE: True when the row's IMAP username or password differs from its
    SMTP username/password. Verified 2026-09-17 against Smartlead's own
    docs (api.smartlead.ai/api-reference/email-accounts/add-smtp,
    api.smartlead.ai/quickstart, api.smartlead.ai/guides/email-warmup,
    smartlead.readme.io/reference/create-an-email-account, and the OpenAPI
    mirror at raw.githubusercontent.com/api-evangelist/smartlead-ai): every
    published `POST /email-accounts/save` example sends exactly ONE
    `user_name`/`password` pair, used for both SMTP and IMAP. The add-smtp
    reference page's prose mentions an optional IMAP override ("IMAP
    username/password, if different from SMTP") and Smartlead's READ-side
    schema (`GET /email-accounts/`) does expose `imap_username`/
    `imap_password`/`is_different_imap_account` fields — but no worked
    example anywhere shows what the WRITE-side field is actually called,
    and the older readme.io schema (updated 10 months before this check)
    omits any IMAP override at all. Rather than guess a write-side field
    name against a 220-mailbox live run, `credentials_body` assumes SMTP
    and IMAP share one login — `cmd_connect` calls this function first and
    stops (`fleet:imap_user_differs`) any row where that assumption is
    false, instead of silently sending an unverified field or silently
    dropping the differing IMAP credential."""
    return (row.get("smtp_user", "") != row.get("imap_user", "") or
            row.get("smtp_password", "") != row.get("imap_password", ""))


def smtp_type(smtp_host: str) -> str:
    """PURE: Smartlead's documented `type` value for a `save` body,
    derived from the SMTP host. Confirmed 2026-09-18 against
    api.smartlead.ai/api-reference/email-accounts/add-smtp's "Configuration
    Examples" section, which gives three worked, host-keyed examples for
    the SAME `/email-accounts/save` endpoint `credentials_body` builds for:
    "Gmail Configuration" (`smtp_host: "smtp.gmail.com"` -> `type:
    "GMAIL"`), "Outlook/Office 365 Configuration" (`smtp_host:
    "smtp.office365.com"` -> `type: "OUTLOOK"`), and "Custom SMTP
    Configuration" (any other host -> `type: "SMTP"`, the request body's
    own field description also lists `SMTP` as one of exactly three valid
    values: `GMAIL`, `OUTLOOK`, `SMTP`). This is the Google-Workspace/
    Microsoft-365-via-app-password case, not OAuth — the (unused, by this
    module's own rule) OAuth-save method's `kind` param is the separate,
    already-correct GMAIL/OUTLOOK choice for `/email-accounts/save-oauth`.
    Case/whitespace-insensitive on the host
    so a CSV cell typed `" SMTP.GMAIL.COM "` still matches."""
    host = (smtp_host or "").strip().lower()
    if host == "smtp.gmail.com":
        return "GMAIL"
    if host == "smtp.office365.com":
        return "OUTLOOK"
    return "SMTP"


def platform_of(raw_account: dict) -> str:
    """PURE: `'google' | 'microsoft' | 'other'` — the platform family a
    CONNECTED Smartlead mailbox belongs to, for the platform-specific pool
    threshold and daily-limit ramp (`fleet_config.json`'s `platforms`
    block). Reuses `smtp_type`'s own host match rather than re-deriving
    it — a mailbox with `smtp_host: 'smtp.gmail.com'` asks "is this a
    Gmail host" exactly once in this module, here and inside
    `credentials_body`. `smtp_type` is only consulted when a host is
    actually present, since `smtp_type("")` returns the catch-all `"SMTP"`
    which carries no platform signal of its own.

    Smartlead's own `type` field (`GMAIL`/`OUTLOOK`/`SMTP`, the same three
    values `smtp_type` derives) is checked too, independently of the host
    — an OAuth-connected mailbox (never touched by `credentials_body`, so
    it has no `smtp_host` this module ever wrote) or a GET row that simply
    doesn't carry `smtp_host` still resolves off `type` alone. Either
    signal being a match is enough (`raw_account`'s `smtp_host`/`type` are
    never expected to disagree in practice)."""
    host = (raw_account.get("smtp_host") or "").strip()
    acct_type = (raw_account.get("type") or "").strip().upper()
    derived = smtp_type(host) if host else ""
    if derived == "GMAIL" or acct_type == "GMAIL":
        return "google"
    if derived == "OUTLOOK" or acct_type == "OUTLOOK":
        return "microsoft"
    return "other"


def ramp_limit(days_in_warmup: int, platform_cfg: dict) -> int:
    """PURE: the daily send-limit ramp formula (adopted plan, design
    §4.2's platform split) — `min(target_limit, entry_limit + ramp_step *
    floor(max(0, days_in_warmup - min_days_in_warmup) / ramp_every_days))`.
    Every key is read with a permissive default so a caller can hand this
    a bare `{}` (no ramp curve configured) and get `entry_limit` (0) back
    rather than raising — `cmd_limits` itself never calls this for a
    platform with no config entry at all (see `fleet:no_platform_config`),
    this is just the pure arithmetic staying total. `ramp_every_days`
    floors to 1 rather than 0 to avoid a divide-by-zero on a malformed
    config entry."""
    min_days = platform_cfg.get("min_days_in_warmup", 0)
    entry_limit = platform_cfg.get("entry_limit", 0)
    ramp_step = platform_cfg.get("ramp_step", 0)
    ramp_every_days = platform_cfg.get("ramp_every_days") or 1
    target_limit = platform_cfg.get("target_limit", entry_limit)
    ramps = max(0, days_in_warmup - min_days) // ramp_every_days
    return min(target_limit, entry_limit + ramp_step * ramps)


def credentials_body(row: dict, *, warmup: dict | None = None, bcc: list[str] | None = None) -> dict:
    """PURE: one CSV row -> the `save_smtp_account` body, in SMARTLEAD's
    OWN documented field names (verified 2026-09-17 — see `imap_mismatch`'s
    docstring for the full source list). This replaces an earlier version
    of this function that sent `smtp_user`/`smtp_password`/`imap_user`/
    `imap_password`/`first_name`/`last_name` — none of which appear in any
    published Smartlead example; every one of those examples uses
    `from_name` (one display-name string — Smartlead has no separate
    first/last fields, and `from_name` is a REQUIRED field: the docs' own
    400 example is `{"error": "from_name is required"}`) and a single
    `user_name`/`password` pair covering both SMTP and IMAP.

    Callers MUST check `imap_mismatch(row)` and stop the row before calling
    this — it assumes `smtp_user == imap_user` and `smtp_password ==
    imap_password`, which `cmd_connect` guarantees by stopping any row
    that isn't (`fleet:imap_user_differs`). The CSV's own 11
    `CREDENTIAL_COLUMNS` are UNCHANGED (`smtp_user`/`smtp_password` are
    still the columns Jay fills in) — only the OUTGOING body's key names
    changed, per `context/process/jay-mailbox-handoff.md`'s CSV contract.

    `email` -> `from_email`; `first_name`+`last_name` -> one `from_name`;
    `smtp_user` -> `user_name`; `smtp_password` -> `password`; the two
    ports cast to `int`; `imap_host`/`imap_port` ride through under their
    own (already-correct) names; `type` is derived per-row from `smtp_host`
    by `smtp_type()` (see its docstring) rather than hardcoded — Google
    Workspace and Microsoft 365 app-password mailboxes get `"GMAIL"`/
    `"OUTLOOK"` respectively, matching Smartlead's own worked examples for
    those exact hosts; anything else stays `"SMTP"`. `max_email_per_day`
    and `signature` are added only when the row's own `daily_limit`/
    `signature` cell is present and non-empty — an absent key, never a
    written-in default, is how a blank cell defers to whatever Smartlead's
    own default is.

    **Fixed 2026-09-18 (live pilot failure) — the warm-up fields are now
    ALWAYS on this body.** The 2026-09-17 fix note below assumed
    `warmup_enabled` defaults to `false` when omitted from `save`; the
    live `fleet connect --apply` pilot the next day proved that wrong —
    Smartlead 400'd all 13/13 mailboxes with `"warmup_enabled" is
    required` (`tools/ingest/runs/2026-09-17-pilot-connect-apply.json`).
    `warmup` is the exact dict `smartlead._ALLOWED_WARMUP_FIELDS` allows
    (`warmup_enabled`, `total_warmup_per_day`, `daily_rampup`,
    `reply_rate_percentage`) — same shape `set_warmup`/`fleet warm` already
    send — merged into the body as-is. `None` (the default, e.g. a direct
    call from a test or a script) falls back to `DEFAULT_WARMUP_CONFIG`.
    `cmd_connect` passes `config['warmup']` on every row by default, or
    `{'warmup_enabled': False}` alone when `--no-warmup` is given (for a
    vendor mailbox that arrives already pre-warmed by its own tool, per
    the double-warmup conflict `context/research/
    smartlead-mailbox-connect-2026-09-17.md` §4 warns about) — deliberately
    NOT the other three fields in that case, since they're meaningless
    once warmup is off and Smartlead's own docs mark them optional.

    **Fixed 2026-09-18 (live pilot failure, same root cause as
    `set_account_bcc`'s fix in `smartlead.py`) — `bcc` now rides on this
    same create call.** The old design connected a mailbox first and set
    its BCC in a SEPARATE write (`set_account_bcc`, called right after
    `save_smtp_account` inside `cmd_connect`) — which is what surfaced the
    live 400 in the first place (`tools/ingest/runs/
    2026-09-17-pilot-connect-apply-2.json`: `set_account_bcc` POSTing
    `{"id", "bcc"}` to `/email-accounts/save` on an already-saved mailbox).
    `bcc` is a documented field on `POST /email-accounts/save` itself
    (api.smartlead.ai/api-reference/email-accounts/add-smtp, "BCC email
    address for all outgoing emails"), so a NEW mailbox can carry it from
    the very first write and never need the separate call at all. `cmd_
    connect` still calls `set_account_bcc` afterward as a belt-and-suspenders
    read-back proof (now safe — `set_account_bcc` itself was fixed to use
    Smartlead's dedicated `POST /email-accounts/{id}` update route, never
    `/save`), and `fleet bcc` still needs `set_account_bcc` on its own for
    every mailbox that predates this column or was connected by hand
    (OAuth). `bcc` defaults to `fleet.REQUIRED_BCC` (`crm@naironai.com`)
    when the caller passes none, comma-joined for a multi-address list —
    same format `set_account_bcc` already sends."""
    smtp_host = row.get("smtp_host", "")
    body = {
        "from_name": " ".join(x for x in (row.get("first_name"), row.get("last_name")) if x).strip(),
        "from_email": row.get("email", ""),
        "user_name": row.get("smtp_user", ""),
        "password": row.get("smtp_password", ""),
        "smtp_host": smtp_host,
        "smtp_port": int(row.get("smtp_port")),
        "imap_host": row.get("imap_host", ""),
        "imap_port": int(row.get("imap_port")),
        "type": smtp_type(smtp_host),
        "bcc": ",".join(bcc) if bcc else REQUIRED_BCC,
    }
    body.update(dict(DEFAULT_WARMUP_CONFIG) if warmup is None else dict(warmup))
    daily_limit = row.get("daily_limit")
    if daily_limit not in (None, ""):
        body["max_email_per_day"] = int(daily_limit)
    signature = row.get("signature")
    if signature not in (None, ""):
        body["signature"] = signature
    return body


def row_problem(row: dict) -> str | None:
    """PURE: `None` when every `CREDENTIAL_COLUMNS` cell is non-empty, else
    the name of the FIRST empty one, in column order — the `detail` on a
    `fleet:missing_credentials` stop."""
    for col in CREDENTIAL_COLUMNS:
        if not (row.get(col) or "").strip():
            return col
    return None


def safe_row(row_or_body: dict) -> dict:
    """PURE: the same dict with every `SECRET_COLUMNS` value replaced by
    `'***'`. Works on a raw CSV row or a `credentials_body` output — both
    use the identical key names for the two secrets. The ONLY shape of a
    credentials row allowed anywhere near a print or a report."""
    out = dict(row_or_body)
    for col in SECRET_COLUMNS:
        if col in out:
            out[col] = "***"
    return out


def _blanked_by_write(before_raw: dict, after_raw: dict, *,
                      ignore: frozenset[str] = frozenset({"bcc", "warmup_stats", "id"})) -> list[str]:
    """PURE: every key that carried a truthy value in `before_raw` and does
    NOT in `after_raw` — sorted, for a deterministic detail string.
    Field-name-agnostic on purpose: `set_account_bcc` POSTs `{"id", "bcc"}`
    to the same `/email-accounts/save` route `save_smtp_account` uses to
    CREATE a mailbox with a full body, and whether a partial body there
    MERGES or UPSERTS the whole object is unverified against the live API
    (design doc + `smartlead.py`'s own docstring both say so). Comparing
    every field generically, rather than naming `smtp_host`/`smtp_user`/…
    up front, means this catches a full-object-upsert bug regardless of
    which fields Smartlead's own GET response happens to carry — this
    module has never seen that shape live. `ignore` excludes the field the
    write was actually FOR (`bcc`) and bookkeeping keys nothing expects to
    survive verbatim (`warmup_stats` is injected locally, never returned by
    Smartlead; `id` cannot change)."""
    blanked = []
    for key, value in before_raw.items():
        if key in ignore or not value:
            continue
        if not after_raw.get(key):
            blanked.append(key)
    return sorted(blanked)


def reputation_ok(value, *, good: tuple[str, ...], min_percent: float) -> bool:
    """PURE. Fails CLOSED: `None`, `""`, or anything unparseable is NOT ok.
    A word (case-insensitive) counts when it's in `good`; a percent-ish
    value ('95%', 95, '95') counts at `>= min_percent`. `warmup_reputation`
    is a '95%' STRING on the live API (fixtures/smartlead/warmup_stats.json)
    and a bare word in Smartlead's own docs — this handles both without
    assuming either."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) >= min_percent
    if not isinstance(value, str):
        return False
    text = value.strip()
    if not text:
        return False
    if text.lower() in good:
        return True
    if text.endswith("%"):
        text = text[:-1]
    try:
        pct = float(text)
    except ValueError:
        return False
    return pct >= min_percent


def warmup_ready(stats: dict | None, *, min_days: int, good: tuple[str, ...],
                 min_percent: float, platform: str | None = None) -> tuple[bool, str]:
    """PURE: `(ready, detail)`. Not ready when `stats` is `None`/empty,
    carries an `error` key (`accounts()` stores `{'error': ...}` for a
    failed per-account stats fetch rather than raising), `days_in_warmup` is
    under `min_days`, or `reputation_ok` fails. `detail` names which,
    verbatim enough to land straight in a ledger row.

    `platform` is optional and purely cosmetic — every existing caller that
    never passes it gets the exact detail string it always has. When a
    caller DOES pass it (`smartlead_pool`, now that `min_days` itself is
    platform-specific), the "too young" detail names both the platform and
    the threshold it was measured against, so a report row reads as "this
    account, on THIS platform, needed THIS many days" rather than a bare
    number with no context for why it differs mailbox to mailbox."""
    if not stats:
        return False, "no warmup stats available"
    if "error" in stats:
        return False, f"warmup stats fetch failed: {stats['error']}"
    days = stats.get("days_in_warmup")
    try:
        days_val = int(days)
    except (TypeError, ValueError):
        days_val = None
    if days_val is None or days_val < min_days:
        platform_note = f" for platform {platform!r} (needs {min_days}+ days)" if platform else ""
        return False, f"days_in_warmup {days!r} < {min_days}{platform_note}"
    reputation = stats.get("warmup_reputation")
    if not reputation_ok(reputation, good=good, min_percent=min_percent):
        return False, f"warmup_reputation {reputation!r} below {min_percent}%"
    return True, ""


def smartlead_pool(accounts: dict[str, "Account"], warmup: dict[str, dict], *,
                   min_days: int = 14,
                   good_reputation: tuple[str, ...] = ("good", "excellent"),
                   min_reputation_percent: float = 90.0,
                   required_bcc: str = REQUIRED_BCC,
                   platforms: dict[str, dict] | None = None,
                   ) -> tuple[list[str], list[dict]]:
    """PURE, no network. `(sorted unique pool emails, exclusions)` — the
    exact return shape `instantly_setup.active_pool` already has, so its
    Smartlead branch (WP13's other unit) is a delegation to this function,
    never a second copy of the rule. THE ONE PLACE fleet readiness is
    decided (design §4.2). Each exclusion is
    `{'email', 'reason', 'detail'}`; FIRST TRUE REASON WINS, in this order:

        1. not account.healthy                       -> 'pool:connection_error'
        2. not warmup_ready(warmup.get(email), ...)   -> 'pool:warmup_incomplete'
        3. not account.from_name                      -> 'pool:no_sender_name'
        4. no signature on the account                -> 'pool:no_signature'
        5. required_bcc not in account.bcc            -> 'pool:no_bcc'

    Signature lives on `acct.raw['signature']` (Smartlead's own field on the
    account, not a normalised `Account` attribute — same posture as reading
    `warmup_stats` off `raw`) because `{{accountSignature}}` was stripped
    from every campaign's copy on the promise that a real one is set here
    (WP12 notes, `context/process/10-smartlead-migration.md` row 23) —
    without this check a mailbox with no sign-off joins the pool exactly
    like one that does, and nothing anywhere would ever say so.

    **Platform-specific admission (adopted plan).** `min_days` is now only
    the fallback for a mailbox `platform_of` calls `'other'` (or any
    platform absent from `platforms`) — Google and Microsoft each get
    their own threshold from `platforms['google'/'microsoft']
    ['min_days_in_warmup']` (`fleet_config.json`, never hardcoded here).
    Google warms faster and starts earlier (14 days); Microsoft's own
    reputation signal takes longer to trust (21) — this is exactly why the
    rule moved off one flat number. The stop reason for "too young" stays
    `pool:warmup_incomplete` either way; only the threshold used, and the
    detail naming it, changes per mailbox.
    """
    platforms = platforms or {}
    pool: list[str] = []
    exclusions: list[dict] = []
    for email in sorted(accounts):
        acct = accounts[email]
        if not acct.healthy:
            exclusions.append({"email": email, "reason": "pool:connection_error",
                                "detail": "account is not healthy (suspended or unreachable)"})
            continue
        platform = platform_of(acct.raw)
        acct_min_days = platforms.get(platform, {}).get("min_days_in_warmup", min_days)
        ready, detail = warmup_ready(warmup.get(email), min_days=acct_min_days,
                                     good=good_reputation, min_percent=min_reputation_percent,
                                     platform=platform)
        if not ready:
            exclusions.append({"email": email, "reason": "pool:warmup_incomplete", "detail": detail})
            continue
        if not acct.from_name:
            exclusions.append({"email": email, "reason": "pool:no_sender_name",
                                "detail": "no from_name set on the account"})
            continue
        if not (acct.raw.get("signature") or "").strip():
            exclusions.append({"email": email, "reason": "pool:no_signature",
                                "detail": "no signature set on the account"})
            continue
        if required_bcc not in acct.bcc:
            exclusions.append({"email": email, "reason": "pool:no_bcc",
                                "detail": f"{required_bcc!r} not in account bcc {acct.bcc!r}"})
            continue
        pool.append(email)
    return sorted(set(pool)), exclusions


def oauth_diff(expected: list[dict], connected: set[str]) -> tuple[list[dict], list[dict]]:
    """PURE: `(present, missing)` — each expected `{email, kind}` sorted by
    whether its (lowercased) email is already in `connected`
    (`provider.accounts()`'s own keys, already lowercased there)."""
    present, missing = [], []
    for item in expected:
        email = (item.get("email") or "").strip().lower()
        if email and email in connected:
            present.append(item)
        else:
            missing.append(item)
    return present, missing


def _load_oauth_expected(path: str) -> list[dict]:
    full = _resolve(path)
    if not os.path.exists(full):
        return []
    with open(full) as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get("mailboxes") or []
    return list(data or [])


# ══════════════════════════════════════════════════════════════ gitignore guard

def _gitignore_guard(csv_path: str) -> bool:
    """True iff `git check-ignore -q <csv_path>` exits 0 from the repo
    root — the ONLY thing standing between a credentials CSV and an
    accidental commit, since `.gitignore` itself is outside this package's
    file list. A path outside the repo (a stray absolute temp path) makes
    git exit non-zero for an unrelated reason ('outside repository'); that
    still correctly reads as "not ignored" here — refusing on any doubt is
    exactly the point of a guard that holds SMTP passwords."""
    try:
        result = subprocess.run(
            ["git", "check-ignore", "-q", csv_path],
            cwd=_repo_root(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return result.returncode == 0


# ══════════════════════════════════════════════════════════════ commands

def _default_provider(apply_: bool) -> SmartleadProvider:
    return SmartleadProvider(dry_run=not apply_)


# ─────────────────────────────────────────────────────── WPL4 unit B: LinkedIn seats

class SeatProviderUnavailable(RuntimeError):
    """Raised by `heyreach_provider` when no HeyReach client could be built
    at all — `heyreach.py` doesn't exist yet (a sibling package's file, in
    the same parallel wave), or the registered factory otherwise can't
    produce one. Never raised for a seat-list read that comes back empty or
    unhealthy — that is `seat_rows`'/`cmd_seats`'s job to report as
    `prep:seat_missing`/`prep:seat_disconnected`, not this."""


def heyreach_provider(dry_run: bool = True):
    """Build a HeyReach `SendingProvider`, lazily and defensively.

    `heyreach.py` is another unit's file in this same WPL4 wave — it may not
    exist yet at import time, or even at run time, so this function is the
    ONLY place `fleet.py` reaches for it, and never at module level (a
    module-level `from .heyreach import ...` would make this whole file fail
    to import whenever that sibling file is absent or mid-edit). Tries the
    shared factory first (`provider.get`, which already knows how to build
    every registered provider by name), then falls back to importing the
    HeyReach module directly — two independent paths to the same object, so
    a factory-registry hiccup alone doesn't take the seat report down with
    it. Only when NEITHER path produces a provider does this raise
    `SeatProviderUnavailable`, carrying both failures' text."""
    from . import provider as provider_mod
    try:
        return provider_mod.get(dry_run=dry_run, name="heyreach")
    except Exception as e1:
        try:
            from .heyreach import HeyReachProvider
        except Exception as e2:
            raise SeatProviderUnavailable(
                f"no HeyReach provider could be built: provider.get(name='heyreach') "
                f"failed ({e1}); direct 'from .heyreach import HeyReachProvider' also "
                f"failed ({e2})"
            ) from e2
        return HeyReachProvider(dry_run=dry_run)


def seat_rows(provider, *, today: str | None = None) -> tuple[list[dict], dict]:
    """READ ONLY, and never raises on a vendor failure — every exception a
    call below can throw is caught and turned into either `summary['error']`
    (an unreadable seat list, the one case that stops the whole report) or a
    per-row `stats_error` (a stats call that failed for one seat, which
    never keeps the rest of the seats from being reported).

    `today` defaults to the current UTC date (`YYYY-MM-DD`); a caller passes
    it explicitly only for a deterministic test.
    """
    if today is None:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    summary = {
        "connected": 0, "total": 0, "required": MIN_LINKEDIN_SEATS,
        "ready": False, "campaign_ids": [], "error": "",
    }

    try:
        accounts = provider.accounts()
    except Exception as e:
        # The one failure mode that means "the seat list itself could not be
        # read" — `cmd_seats` turns this into `prep:seat_unreadable`, never
        # `prep:seat_missing` (a real zero is a different fact from "we
        # couldn't ask").
        summary["error"] = str(e)
        return [], summary

    try:
        campaign_ids = [c.id for c in provider.campaigns()]
    except Exception:
        # `stats/GetOverallStats` 400s without `campaignIds` (research §6a)
        # regardless of WHY the campaign list came back empty, so a raised
        # `campaigns()` is treated exactly like an empty one: every seat's
        # stats call is skipped with a `stats_error`, but the seat list
        # itself is still reported.
        campaign_ids = []
    summary["campaign_ids"] = campaign_ids

    rows: list[dict] = []
    connected_count = 0
    for email, acct in sorted(accounts.items()):
        raw = acct.raw or {}
        connected = bool(acct.healthy)
        if connected:
            connected_count += 1

        if isinstance(acct.daily_limit, int) and not isinstance(acct.daily_limit, bool) \
                and acct.daily_limit > 0:
            daily_limit, limit_source = acct.daily_limit, "vendor"
        else:
            # Research §2b is explicit: HeyReach exposes no per-seat numeric
            # limit on the account object today, so 'ours' is the expected
            # path, not an error to fix.
            daily_limit, limit_source = LINKEDIN_DAILY_LIMIT_PER_SEAT, "ours"

        seat_id = str(raw.get("id", "") or "")
        sends_today = None
        messages_today = None
        stats_error = ""
        if not campaign_ids:
            stats_error = ("no HeyReach campaigns to scope /stats/GetOverallStats to "
                            "(it 400s without campaignIds)")
        elif not hasattr(provider, "_request"):
            stats_error = "provider has no _request escape hatch for stats/GetOverallStats"
        else:
            try:
                resp = provider._request("POST", "/stats/GetOverallStats", {
                    "campaignIds": campaign_ids,
                    "accountIds": [seat_id],
                    "startDate": f"{today}T00:00:00Z",
                    "endDate": f"{today}T23:59:59Z",
                })
                overall = (resp or {}).get("overallStats") or {}
                sends_today = overall.get("connectionsSent")
                messages_today = overall.get("messagesSent")
            except Exception as e:
                stats_error = str(e)

        rows.append({
            "seat_id": seat_id,
            "email": email,
            "name": f"{raw.get('firstName', '')} {raw.get('lastName', '')}".strip(),
            "profile_url": raw.get("profileUrl", "") or "",
            "connected": connected,
            "daily_limit": daily_limit,
            "limit_source": limit_source,
            "sends_today": sends_today,
            "messages_today": messages_today,
            "stats_error": stats_error,
        })

    summary["connected"] = connected_count
    summary["total"] = len(rows)
    summary["ready"] = connected_count >= MIN_LINKEDIN_SEATS
    return rows, summary


def cmd_seats(*, label: str | None = None, provider=None,
             directory: str | None = None) -> tuple[int, dict]:
    """`python3 -m tools.ingest.fleet seats` — the LinkedIn seat report.
    Read-only, no `--apply` anywhere on this command. One synthetic ledger
    row (`seat_quorum`) always arrives first and carries the go/no-go fact;
    one row per seat the vendor returned follows. See `reasons.py`'s
    `FLEET_REASONS['seats']`/`FLEET_FLAGS['seats']` for what each code means."""
    started = now_iso()
    label = label or "heyreach-seats"
    led = Ledger("fleet", vocabulary=FLEET_REASONS, flag_vocabulary=FLEET_FLAGS)
    stage = led.stage("seats")

    provider_error: str | None = None
    if provider is None:
        try:
            provider = heyreach_provider(dry_run=True)
        except SeatProviderUnavailable as e:
            provider_error = str(e)

    if provider_error is not None:
        rows: list[dict] = []
        summary = {
            "connected": 0, "total": 0, "required": MIN_LINKEDIN_SEATS,
            "ready": False, "campaign_ids": [], "error": provider_error,
        }
    else:
        rows, summary = seat_rows(provider)

    stage.arrive("seat_quorum")
    if summary["ready"]:
        stage.pass_on("seat_quorum")
    elif summary["error"]:
        stage.stop("seat_quorum", "prep:seat_unreadable", detail=summary["error"])
    else:
        detail = (
            f"{summary['connected']} of {summary['total']} usable LinkedIn seats "
            f"connected, need >= {MIN_LINKEDIN_SEATS}. Cross-check by hand in the "
            f"HeyReach UI (LinkedIn Accounts panel) before concluding the seats are "
            f"gone: on 2026-09-16, li_account/GetAll returned 0 while seat 210622 was "
            f"still attributed on the campaign and the inbox with authIsValid: true "
            f"(research §3/§8) — a zero count here may be the same read gap, not a "
            f"real zero."
        )
        stage.stop("seat_quorum", "prep:seat_missing", detail=detail)

    for i, row in enumerate(rows, start=1):
        email = row["email"]
        rid = email if email else f"row{i}:<blank>"
        stage.arrive(rid)
        if row["connected"]:
            stage.pass_on(rid)
            if row["sends_today"] is not None and row["sends_today"] >= row["daily_limit"]:
                stage.flag(rid, "prep:seat_over_limit")
            if row["limit_source"] == "ours":
                stage.flag(rid, "prep:seat_limit_assumed")
            if row["sends_today"] is None:
                stage.flag(rid, "prep:seat_stats_unavailable", detail=row["stats_error"])
        else:
            stage.stop(rid, "prep:seat_disconnected",
                      detail=f"seat_id={row['seat_id']} profile_url={row['profile_url']}")

    for row in rows:
        print(f"{row['email']}  id={row['seat_id']}  limit={row['daily_limit']}  "
              f"sent_today={row['sends_today']}  connected={'y' if row['connected'] else 'n'}")
    print(f"{summary['connected']} of {MIN_LINKEDIN_SEATS} LinkedIn seats connected")

    ended = now_iso()
    _, report = write_report(tool=TOOL, label=label, ledger=led, started=started,
                             ended=ended, applied=False,
                             extra={"seats": rows, "summary": summary}, directory=directory)
    if not report.get("balanced", True):
        print(led.render(), file=sys.stderr)
        return 1, report
    return 0, report


def cmd_connect(csv_path: str, *, apply_: bool = False, label: str | None = None,
                config: dict | None = None, provider: SmartleadProvider | None = None,
                directory: str | None = None, no_warmup: bool = False) -> tuple[int, dict]:
    """The whole `connect` command, minus argument parsing and the
    gitignore guard — `main()` runs the guard before this is ever reached,
    which is what lets tests exercise this directly against a fixture CSV
    that (correctly) is not itself gitignored.

    `no_warmup=True` (the CLI's `--no-warmup`) is for a vendor mailbox that
    arrives already pre-warmed by the vendor's own tool — every row's
    `credentials_body` still carries `warmup_enabled`, just set to `False`,
    never the other three warmup fields (see `credentials_body`'s
    docstring). Default `False` sends `config['warmup']` — every field
    `fleet warm`'s `set_warmup` would send — on the SAME create call,
    fixing the 2026-09-17 pilot's `"warmup_enabled" is required` 400
    (`tools/ingest/runs/2026-09-17-pilot-connect-apply.json`)."""
    started = now_iso()
    label = label or "fleet-connect"
    config = config or load_config()
    warmup_body = {"warmup_enabled": False} if no_warmup else dict(config["warmup"])
    provider = provider or _default_provider(apply_)
    led = Ledger("fleet", vocabulary=FLEET_REASONS, flag_vocabulary=FLEET_FLAGS)
    cred_stage = led.stage("credentials")
    connect_stage = led.stage("connect", input="credentials")
    rows_out: list[dict] = []

    if not os.path.exists(csv_path):
        print(f"no credentials CSV at {csv_path} - Jay has not delivered it yet")
        ended = now_iso()
        _, report = write_report(tool=TOOL, label=label, ledger=led, started=started,
                                 ended=ended, applied=apply_, extra={"accounts": rows_out},
                                 directory=directory)
        return 0, report

    rows, header_problems = read_credentials(csv_path)
    if header_problems:
        for col in header_problems:
            print(f"credentials CSV missing required column: {col}", file=sys.stderr)
        return 2, {}

    existing = provider.accounts(warmup_stats=False)
    survivors: list[tuple[str, dict, str]] = []
    seen_emails: set[str] = set()
    for i, row in enumerate(rows, start=1):
        email = (row.get("email") or "").strip()
        # A second row for an email already arrived this run would otherwise
        # reuse the SAME rid (the email string) a second time — `Stage.
        # arrive` raises `LedgerError` on that, uncaught, which used to kill
        # the whole run before any report was written. Give the repeat row
        # its own rid (so the ledger never sees two arrivals of one id) and
        # stop it with a real reason instead of crashing.
        if email and email.lower() in seen_emails:
            rid = f"row{i}:{email}"
            cred_stage.arrive(rid)
            cred_stage.stop(rid, "fleet:duplicate_email",
                            detail=f"{email} already arrived earlier in this CSV")
            rows_out.append({"email": email, "result": "duplicate",
                             "vendor_message": None, "bcc_set": False})
            continue
        if email:
            seen_emails.add(email.lower())
        rid = email if email else f"row{i}:<blank>"
        cred_stage.arrive(rid)
        problem = row_problem(row)
        if problem is not None:
            cred_stage.stop(rid, "fleet:missing_credentials", detail=problem)
            continue
        if imap_mismatch(row):
            cred_stage.stop(rid, "fleet:imap_user_differs",
                            detail="smtp_user/smtp_password and imap_user/imap_password "
                                   "differ; Smartlead's documented save body has no "
                                   "confirmed separate IMAP credential field")
            continue
        if email.lower() in existing:
            cred_stage.stop(rid, "fleet:already_connected", detail="")
            existing_acct = existing[email.lower()]
            rows_out.append({
                "email": email, "result": "skipped", "vendor_message": None,
                "bcc_set": REQUIRED_BCC in existing_acct.bcc,
            })
            continue
        cred_stage.pass_on(rid)
        survivors.append((rid, row, email))

    # Sticky for the rest of THIS run only: the first row that proves
    # `set_account_bcc`'s write blanked another field means the underlying
    # `/email-accounts/save` route is a full-object upsert, not a merge —
    # every subsequent bcc write on this same route would corrupt the
    # mailbox it just connected identically. Stop attempting it rather than
    # compound the damage across the whole CSV; `fleet bcc` backfills once
    # the route is fixed or confirmed safe.
    bcc_route_unsafe = False
    for rid, row, email in survivors:
        connect_stage.arrive(rid)
        try:
            created = provider.save_smtp_account(
                credentials_body(row, warmup=warmup_body, bcc=config["bcc"]))
        except Exception as e:
            connect_stage.stop(rid, "fleet:connect_failed", detail=str(e))
            rows_out.append({"email": email, "result": "failed",
                              "vendor_message": str(e), "bcc_set": False})
            continue
        if bcc_route_unsafe:
            connect_stage.flag(rid, "fleet:bcc_not_set",
                               detail="skipped: an earlier row this run proved "
                                      "the bcc-write route blanks other fields")
            connect_stage.pass_on(rid)
            rows_out.append({"email": email, "result": "connected",
                              "vendor_message": "bcc write skipped: an earlier "
                              "write this run corrupted another mailbox",
                              "bcc_set": False})
            continue
        bcc_set, vendor_message = True, None
        before_raw = dict(created.raw)
        try:
            provider.set_account_bcc(email, config["bcc"])
        except Exception as e:
            bcc_set, vendor_message = False, str(e)
            connect_stage.flag(rid, "fleet:bcc_not_set", detail=str(e))
            connect_stage.pass_on(rid)
            rows_out.append({"email": email, "result": "connected",
                              "vendor_message": vendor_message, "bcc_set": bcc_set})
            continue
        # Nothing was actually written in dry run (`set_account_bcc` no-ops),
        # so re-reading accounts() here would compare a synthetic dry-run
        # stub against a live fixture and false-positive every time — the
        # corruption check only makes sense once a real write happened.
        blanked = []
        if apply_:
            after_acct = provider.accounts(warmup_stats=False).get(email.lower())
            blanked = _blanked_by_write(before_raw, dict(after_acct.raw) if after_acct else {})
        if blanked:
            bcc_route_unsafe = True
            detail = (f"account-save route blanked field(s) on write: {', '.join(blanked)}"
                      f" — treating the bcc-write route as unsafe for the rest of this run")
            connect_stage.stop(rid, "fleet:bcc_write_unsafe", detail=detail)
            rows_out.append({"email": email, "result": "connected_unsafe",
                              "vendor_message": detail, "bcc_set": False})
            continue
        connect_stage.pass_on(rid)
        rows_out.append({"email": email, "result": "connected",
                          "vendor_message": vendor_message, "bcc_set": bcc_set})

    for row in rows_out:
        line = f"{row['email']}  {row['result']}  bcc_set={row['bcc_set']}"
        if row["vendor_message"]:
            line += f"  {row['vendor_message']}"
        print(line)

    ended = now_iso()
    _, report = write_report(tool=TOOL, label=label, ledger=led, started=started,
                             ended=ended, applied=apply_, extra={"accounts": rows_out},
                             directory=directory)
    if not report.get("balanced", True):
        print(led.render(), file=sys.stderr)
        return 1, report
    return 0, report


def cmd_warm(*, apply_: bool = False, label: str | None = None, config: dict | None = None,
            provider: SmartleadProvider | None = None, directory: str | None = None) -> tuple[int, dict]:
    """`acct.warmed` (from `smartlead.to_account`) means "warmup is switched
    on at all" — Smartlead's `warmup_status in ('ACTIVE', ...)` — never "is
    configured the way `fleet_config.json` says". Skipping every already-on
    mailbox on that signal used to mean design §4.2's actual settings
    (`total_warmup_per_day`, `daily_rampup`, `reply_rate_percentage`) were
    POSTed to zero mailboxes on a fleet Smartlead already had warming (every
    OAuth mailbox, and any SMTP box someone flipped on by hand) — the
    `days_in_warmup >= 14` pool gate would then be measuring a ramp nobody
    ever actually tuned. `set_warmup` is a plain config POST, not a
    warmup-restart action, so it is safe to call on every healthy mailbox
    regardless of `acct.warmed` — a mailbox that was already warming keeps
    warming, just now provably under OUR settings. `fleet:already_warm`
    stays as an informational flag (a mailbox that walked in already
    switched on is worth knowing about) but no longer skips the write."""
    started = now_iso()
    label = label or "fleet-warm"
    config = config or load_config()
    provider = provider or _default_provider(apply_)
    led = Ledger("fleet", vocabulary=FLEET_REASONS, flag_vocabulary=FLEET_FLAGS)
    stage = led.stage("warm")
    accounts = provider.accounts(warmup_stats=True)
    rows_out: list[dict] = []

    for email, acct in sorted(accounts.items()):
        stage.arrive(email)
        if not acct.healthy:
            stage.stop(email, "fleet:warmup_not_ready", detail="account is not healthy")
            rows_out.append({"email": email, "result": "not_ready", "vendor_message": None})
            continue
        was_warmed = acct.warmed
        try:
            provider.set_warmup(email, config["warmup"])
        except Exception as e:
            stage.stop(email, "fleet:warmup_failed", detail=str(e))
            rows_out.append({"email": email, "result": "failed", "vendor_message": str(e)})
            continue
        stage.pass_on(email)
        if was_warmed:
            stage.flag(email, "fleet:already_warm")
        rows_out.append({"email": email,
                         "result": "reconfigured" if was_warmed else "warming",
                         "vendor_message": None})

    for row in rows_out:
        line = f"{row['email']}  {row['result']}"
        if row["vendor_message"]:
            line += f"  {row['vendor_message']}"
        print(line)

    ended = now_iso()
    _, report = write_report(tool=TOOL, label=label, ledger=led, started=started,
                             ended=ended, applied=apply_, extra={"accounts": rows_out},
                             directory=directory)
    if not report.get("balanced", True):
        print(led.render(), file=sys.stderr)
        return 1, report
    return 0, report


def cmd_bcc(*, apply_: bool = False, label: str | None = None, config: dict | None = None,
           provider: SmartleadProvider | None = None, directory: str | None = None) -> tuple[int, dict]:
    """The backfill `connect` alone can never do. `cmd_connect` only ever
    calls `set_account_bcc` inside its own `survivors` loop — mailboxes it
    JUST created via `save_smtp_account` — so an OAuth mailbox (connected
    by hand in the Smartlead UI, per this module's rule 1) or an SMTP
    mailbox that was already connected before this rule existed never goes
    through that write path at all, and `pool:no_bcc` holds it out of the
    shared pool forever. This command is the ONLY other place
    `set_account_bcc` is called: every mailbox currently in
    `provider.accounts()` that doesn't already carry `REQUIRED_BCC` gets it
    written; one that already has it is passed and flagged
    `fleet:bcc_already_set` rather than re-written for no reason. Creates
    nothing, activates nothing — same posture as `connect`/`warm`."""
    started = now_iso()
    label = label or "fleet-bcc"
    config = config or load_config()
    provider = provider or _default_provider(apply_)
    led = Ledger("fleet", vocabulary=FLEET_REASONS, flag_vocabulary=FLEET_FLAGS)
    stage = led.stage("bcc")
    accounts = provider.accounts(warmup_stats=False)
    rows_out: list[dict] = []

    # Sticky for the rest of THIS run only — see cmd_connect's identical
    # guard for why: the first row that proves the write blanks other
    # fields means the route does that to every mailbox, and this command's
    # whole job is walking the ENTIRE fleet (150-220 mailboxes at real
    # scale, restored OAuth M365 boxes included), so a confirmed bug here
    # would otherwise corrupt the lot before anyone could stop it.
    bcc_route_unsafe = False
    for email, acct in sorted(accounts.items()):
        stage.arrive(email)
        if REQUIRED_BCC in acct.bcc:
            stage.pass_on(email)
            stage.flag(email, "fleet:bcc_already_set")
            rows_out.append({"email": email, "result": "already_set", "vendor_message": None})
            continue
        if bcc_route_unsafe:
            stage.stop(email, "fleet:bcc_skipped_unsafe_route",
                      detail="an earlier row this run proved the bcc-write route "
                             "blanks other fields; refusing to risk this one too")
            rows_out.append({"email": email, "result": "skipped_unsafe", "vendor_message": None})
            continue
        before_raw = dict(acct.raw)
        try:
            provider.set_account_bcc(email, config["bcc"])
        except Exception as e:
            stage.stop(email, "fleet:bcc_failed", detail=str(e))
            rows_out.append({"email": email, "result": "failed", "vendor_message": str(e)})
            continue
        # Nothing was actually written in dry run (`set_account_bcc`
        # no-ops), so this only re-reads and compares once a real write
        # happened — see cmd_connect's identical note.
        blanked = []
        if apply_:
            after_acct = provider.accounts(warmup_stats=False).get(email)
            blanked = _blanked_by_write(before_raw, dict(after_acct.raw) if after_acct else {})
        if blanked:
            bcc_route_unsafe = True
            detail = (f"account-save route blanked field(s) on write: {', '.join(blanked)}"
                      f" — treating the bcc-write route as unsafe for the rest of this run")
            stage.stop(email, "fleet:bcc_write_unsafe", detail=detail)
            rows_out.append({"email": email, "result": "unsafe", "vendor_message": detail})
            continue
        stage.pass_on(email)
        rows_out.append({"email": email, "result": "set", "vendor_message": None})

    for row in rows_out:
        line = f"{row['email']}  {row['result']}"
        if row["vendor_message"]:
            line += f"  {row['vendor_message']}"
        print(line)

    ended = now_iso()
    _, report = write_report(tool=TOOL, label=label, ledger=led, started=started,
                             ended=ended, applied=apply_, extra={"accounts": rows_out},
                             directory=directory)
    if not report.get("balanced", True):
        print(led.render(), file=sys.stderr)
        return 1, report
    return 0, report


def cmd_report(*, label: str | None = None, config: dict | None = None,
              provider: SmartleadProvider | None = None, directory: str | None = None) -> tuple[int, dict]:
    """READ-ONLY: no `--apply` flag exists on this command at all."""
    started = now_iso()
    label = label or "fleet-report"
    config = config or load_config()
    provider = provider or SmartleadProvider(dry_run=True)
    led = Ledger("fleet", vocabulary=FLEET_REASONS, flag_vocabulary=FLEET_FLAGS)
    stage = led.stage("survey")

    accounts = provider.accounts(warmup_stats=True)
    # Account.raw carries its own warmup-stats body already (WP11's
    # `to_account`) — build the map from that instead of a second round of
    # calls, exactly as the spec requires.
    warmup = {email: (acct.raw.get("warmup_stats") or {}) for email, acct in accounts.items()}
    # `fleet_config.json`'s own comment says its pool block is meant to be
    # edited, never hardcoded here — read it, same as `instantly_setup.
    # active_pool`'s smartlead branch does.
    pool_cfg = config.get("pool") or {}
    pool_emails, exclusions = smartlead_pool(
        accounts, warmup,
        min_days=pool_cfg.get("min_days_in_warmup", 14),
        good_reputation=tuple(pool_cfg.get("good_reputation", ("good", "excellent"))),
        min_reputation_percent=float(pool_cfg.get("min_reputation_percent", 90)),
        required_bcc=REQUIRED_BCC,
        platforms=config.get("platforms") or {},
    )
    pool_set = set(pool_emails)
    excl_by_email = {e["email"]: e for e in exclusions}

    lines: list[str] = []
    for email, acct in sorted(accounts.items()):
        stage.arrive(email)
        stats = warmup.get(email) or {}
        bcc_y = "y" if REQUIRED_BCC in acct.bcc else "n"
        pool_y = "y" if email in pool_set else "n"
        lines.append(
            f"{email}  days={stats.get('days_in_warmup')}  "
            f"rep={stats.get('warmup_reputation')}  limit={acct.daily_limit}  "
            f"bcc={bcc_y}  pool={pool_y}"
        )
        if email in pool_set:
            stage.pass_on(email)
        else:
            excl = excl_by_email.get(email)
            reason = (excl or {}).get("reason", "pool:connection_error")
            detail = (excl or {}).get("detail", "")
            stage.stop(email, "fleet:not_pool_ready", detail=f"{reason}: {detail}")

    for line in lines:
        print(line)
    print(f"{len(pool_set)} of {len(accounts)} mailboxes are pool-ready")

    ended = now_iso()
    _, report = write_report(tool=TOOL, label=label, ledger=led, started=started,
                             ended=ended, applied=False,
                             extra={"pool": pool_emails, "exclusions": exclusions},
                             directory=directory)
    if not report.get("balanced", True):
        print(led.render(), file=sys.stderr)
        return 1, report
    return 0, report


def cmd_limits(*, apply_: bool = False, label: str | None = None, config: dict | None = None,
              provider: SmartleadProvider | None = None, directory: str | None = None) -> tuple[int, dict]:
    """`fleet limits` — sets each connected account's daily send limit
    (`message_per_day`, the field name design/§4.2's adopted plan gives
    `SmartleadProvider.set_daily_limit`, the SAME update route
    `set_account_bcc` now uses — `POST /email-accounts/{id}`) along its
    platform's ramp curve (`fleet_config.json`'s `platforms` block,
    `ramp_limit`). Dry run by default, exactly `connect`/`warm`/`bcc`'s own
    posture — `--apply` is the only thing that writes.

    An account younger than its platform's `min_days_in_warmup` is not in
    the pool yet (the same threshold `smartlead_pool` gates admission on)
    — its current limit is left exactly alone and it is reported
    `fleet:not_admitted`, never ramped. An account whose platform has no
    `platforms` entry at all (today, `other`) has no ramp curve to compute
    a desired limit from — passed and flagged `fleet:no_platform_config`
    rather than stopped, since this is a config gap, not a per-account
    problem. Idempotent: a desired limit equal to the account's current one
    is passed and flagged `fleet:limit_already_set`, no write issued."""
    started = now_iso()
    label = label or "fleet-limits"
    config = config or load_config()
    provider = provider or _default_provider(apply_)
    led = Ledger("fleet", vocabulary=FLEET_REASONS, flag_vocabulary=FLEET_FLAGS)
    stage = led.stage("limits")
    accounts = provider.accounts(warmup_stats=True)
    platforms_cfg = config.get("platforms") or {}
    pool_cfg = config.get("pool") or {}
    fallback_min_days = pool_cfg.get("min_days_in_warmup", 14)
    rows_out: list[dict] = []

    for email, acct in sorted(accounts.items()):
        stage.arrive(email)
        platform = platform_of(acct.raw)
        plat_cfg = platforms_cfg.get(platform)
        stats = acct.raw.get("warmup_stats") or {}
        days = stats.get("days_in_warmup")
        try:
            days_val = int(days)
        except (TypeError, ValueError):
            days_val = None

        if plat_cfg is None:
            stage.pass_on(email)
            stage.flag(email, "fleet:no_platform_config")
            rows_out.append({"email": email, "platform": platform, "days_in_warmup": days,
                            "current_limit": acct.daily_limit, "desired_limit": acct.daily_limit,
                            "result": "no_platform_config", "vendor_message": None})
            continue

        min_days = plat_cfg.get("min_days_in_warmup", fallback_min_days)
        if days_val is None or days_val < min_days:
            stage.stop(email, "fleet:not_admitted",
                      detail=f"days_in_warmup {days!r} < {min_days} for platform {platform!r}")
            rows_out.append({"email": email, "platform": platform, "days_in_warmup": days,
                            "current_limit": acct.daily_limit, "desired_limit": acct.daily_limit,
                            "result": "not_admitted", "vendor_message": None})
            continue

        desired = ramp_limit(days_val, plat_cfg)
        if desired == acct.daily_limit:
            stage.pass_on(email)
            stage.flag(email, "fleet:limit_already_set")
            rows_out.append({"email": email, "platform": platform, "days_in_warmup": days_val,
                            "current_limit": acct.daily_limit, "desired_limit": desired,
                            "result": "already_set", "vendor_message": None})
            continue

        if apply_:
            try:
                provider.set_daily_limit(email, desired)
            except Exception as e:
                stage.stop(email, "fleet:limits_failed", detail=str(e))
                rows_out.append({"email": email, "platform": platform, "days_in_warmup": days_val,
                                "current_limit": acct.daily_limit, "desired_limit": desired,
                                "result": "failed", "vendor_message": str(e)})
                continue
        stage.pass_on(email)
        rows_out.append({"email": email, "platform": platform, "days_in_warmup": days_val,
                        "current_limit": acct.daily_limit, "desired_limit": desired,
                        "result": "set" if apply_ else "would_set", "vendor_message": None})

    for row in rows_out:
        line = (f"{row['email']}  platform={row['platform']}  days={row['days_in_warmup']}  "
               f"current={row['current_limit']}  desired={row['desired_limit']}  "
               f"result={row['result']}")
        if row["vendor_message"]:
            line += f"  {row['vendor_message']}"
        print(line)

    ended = now_iso()
    _, report = write_report(tool=TOOL, label=label, ledger=led, started=started,
                             ended=ended, applied=apply_, extra={"accounts": rows_out},
                             directory=directory)
    if not report.get("balanced", True):
        print(led.render(), file=sys.stderr)
        return 1, report
    return 0, report


def cmd_oauth_status(*, path: str | None = None, label: str | None = None,
                     provider: SmartleadProvider | None = None,
                     directory: str | None = None) -> tuple[int, dict]:
    """READ-ONLY: no `--apply` flag exists on this command at all."""
    started = now_iso()
    label = label or "fleet-oauth-status"
    path = path or DEFAULT_OAUTH_EXPECTED
    provider = provider or SmartleadProvider(dry_run=True)
    expected = _load_oauth_expected(path)

    if not expected:
        print(f"no expected OAuth mailboxes listed in {path}")
        ended = now_iso()
        led = Ledger("fleet", vocabulary=FLEET_REASONS, flag_vocabulary=FLEET_FLAGS)
        _, report = write_report(tool=TOOL, label=label, ledger=led, started=started,
                                 ended=ended, applied=False, extra={"missing": [], "present": []},
                                 directory=directory)
        return 0, report

    led = Ledger("fleet", vocabulary=FLEET_REASONS, flag_vocabulary=FLEET_FLAGS)
    stage = led.stage("oauth")
    connected = set(provider.accounts(warmup_stats=False).keys())
    present, missing = oauth_diff(expected, connected)

    # Positional rid, exactly `cmd_connect`'s fix for a duplicate CSV row:
    # the bare (lowercased) email was the rid before this fix, so a second
    # row for the same address (this file is meant to hold up to 147
    # restored M365 addresses assembled by hand or by export, where a
    # duplicate row is ordinary) reused that rid and hit `Stage.arrive`'s
    # "row arrived twice" `LedgerError`, uncaught — and TWO blank-email
    # entries collided on the identical rid `""`, which also stopped under
    # an identity-less row a report could never name. `row{i}:<email>` /
    # `row{i}:<blank>` gives every row its own identity regardless of what
    # its email cell holds; only a REAL duplicate (non-blank, case-folded)
    # gets its own explicit stop rather than silently losing the ledger.
    seen_emails: set[str] = set()
    for i, item in enumerate(expected, start=1):
        email = (item.get("email") or "").strip().lower()
        if email and email in seen_emails:
            rid = f"row{i}:{email}"
            stage.arrive(rid)
            stage.stop(rid, "fleet:oauth_duplicate_email",
                      detail=f"{email} already arrived earlier in {path}")
            continue
        if email:
            seen_emails.add(email)
        rid = email if email else f"row{i}:<blank>"
        stage.arrive(rid)
        if email and email in connected:
            stage.pass_on(rid)
        else:
            stage.stop(rid, "fleet:oauth_not_connected", detail=item.get("kind", ""))

    print(f"{len(missing)} of {len(expected)} OAuth mailboxes remain to be "
          f"clicked through in the Smartlead UI")
    for item in missing:
        print(f"{item.get('email')}  {item.get('kind')}")

    ended = now_iso()
    _, report = write_report(tool=TOOL, label=label, ledger=led, started=started,
                             ended=ended, applied=False,
                             extra={"missing": missing, "present": present},
                             directory=directory)
    if not report.get("balanced", True):
        print(led.render(), file=sys.stderr)
        return 1, report
    return 0, report


# ══════════════════════════════════════════════════════════════ CLI entry

def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)

    if argv and argv[0] == "--selftest":
        from . import test_fleet
        return test_fleet.main()

    parser = argparse.ArgumentParser(prog="python3 -m tools.ingest.fleet")
    sub = parser.add_subparsers(dest="command", required=True)

    p_connect = sub.add_parser("connect")
    p_connect.add_argument("--csv", default=DEFAULT_CSV)
    p_connect.add_argument("--apply", action="store_true")
    p_connect.add_argument("--label", default=None)
    # For a vendor mailbox pre-warmed by the vendor's own tool — see
    # `cmd_connect`'s docstring and `credentials_body`'s for why this sends
    # `warmup_enabled: False` alone rather than skipping the field.
    p_connect.add_argument("--no-warmup", action="store_true")

    p_warm = sub.add_parser("warm")
    p_warm.add_argument("--apply", action="store_true")
    p_warm.add_argument("--label", default=None)

    p_bcc = sub.add_parser("bcc")
    p_bcc.add_argument("--apply", action="store_true")
    p_bcc.add_argument("--label", default=None)

    p_limits = sub.add_parser("limits")
    p_limits.add_argument("--apply", action="store_true")
    p_limits.add_argument("--label", default=None)

    sub.add_parser("report")
    sub.add_parser("oauth-status")
    sub.add_parser("seats")
    # `--label` only, added via `.choices` rather than a captured variable so
    # the registration line above stays the exact bare
    # `sub.add_parser("seats")` the structural test
    # (`test_seats_has_no_apply_flag`, extending `test_report_has_no_apply_
    # flag`'s pattern) pins — this command carries no `--apply` and no other
    # flag, `--label` is the one exception every run-report-writing command
    # in this file already exposes.
    sub.choices["seats"].add_argument("--label", default=None)

    args = parser.parse_args(argv)

    if args.command == "connect":
        # Existence comes before the guard, deliberately: a path that holds
        # no file holds no SMTP passwords, so there is nothing yet for the
        # guard to protect. This is what keeps the default path — Jay's CSV
        # not delivered yet — reaching `cmd_connect`'s own "no credentials
        # CSV" branch (which prints the same and returns 0 with a written,
        # balanced, zero-row report) instead of dying here on a codebase
        # `.gitignore` that (correctly) doesn't name a file that isn't there.
        # The moment a real file lands at that path, THIS check sees it and
        # the guard below runs before a single byte of it is read.
        resolved = args.csv if os.path.isabs(args.csv) else os.path.join(_repo_root(), args.csv)
        if os.path.exists(resolved) and not _gitignore_guard(args.csv):
            print(f"refusing to read {args.csv}: it is not gitignored, "
                  f"and this file holds SMTP passwords", file=sys.stderr)
            return 2
        code, _ = cmd_connect(args.csv, apply_=args.apply, label=args.label,
                             no_warmup=args.no_warmup)
        return code

    if args.command == "warm":
        code, _ = cmd_warm(apply_=args.apply, label=args.label)
        return code

    if args.command == "bcc":
        code, _ = cmd_bcc(apply_=args.apply, label=args.label)
        return code

    if args.command == "limits":
        code, _ = cmd_limits(apply_=args.apply, label=args.label)
        return code

    if args.command == "report":
        code, _ = cmd_report()
        return code

    if args.command == "oauth-status":
        code, _ = cmd_oauth_status()
        return code

    if args.command == "seats":
        code, _ = cmd_seats(label=args.label)
        return code

    return 2  # pragma: no cover — argparse's `required=True` never lets this through


if __name__ == "__main__":
    sys.exit(main())
