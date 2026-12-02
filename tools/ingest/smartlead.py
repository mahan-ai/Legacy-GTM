"""
`SmartleadProvider` — the Smartlead client behind the `SendingProvider`
interface (`tools/ingest/provider.py`), built for WP11 of the migration
(`context/process/10-smartlead-migration.md`). The Instantly precedent this
mirrors is `tools/ingest/instantly.py`; the read-back-or-it-didn't-happen
posture it copies is `instantly_setup._verify_patch`.

Four hard rules, non-negotiable, all from the design:

1. **Auth is `?api_key=<key>` as a QUERY PARAMETER, never a header.** It
   lands in Smartlead's own access logs, so a built URL is never logged,
   never put in an exception message, never printed — every message that
   names a URL goes through `redact()` first.
2. **The delay inversion, both directions, lives ONLY here.** Ours is
   days-to-wait-AFTER a step (last step always 0); Smartlead's
   `seq_delay_details.delay_in_days` is days-to-wait-BEFORE this step,
   measured from the previous one. `preflight.delays_ok` is never edited and
   never learns this — this is the exact bug class ([0,3,5] vs [3,5,0]) that
   double-sent two live campaigns in September.
3. **A campaign's BCC is the INTERSECTION of its assigned accounts' `bcc`
   fields, never the union.** Smartlead has no per-campaign BCC; the address
   lives on the mailbox. An empty pool reads `()`, so the check fails rather
   than vacuously passing.
4. **Nothing here truncates `custom_fields`.** `CUSTOM_FIELD_CAP` stays
   `None` until `--smoke` answers §7 Q3 with a live measurement.

Everything else — status vocabulary, event mapping, the fleet-only
extension methods — exists so a judge in `preflight.py` or a caller in
`dispatch.py` never has to learn a Smartlead word. The provider adapts to
our vocabulary, never the other way round (design §0).

Imports only from the standard library plus `.provider`, `.reasons`,
`.ledger`, `.report` — never `attio.py`, `account_state.py`, `dispatch.py`
or `preflight.py` at module level (a cycle, and this module has to stay
importable inside the Lambda). The `.reasons` import is deferred into the
`--smoke` function itself, because `SMOKE_STAGES`/`SMOKE_REASONS`/
`SMOKE_FLAGS` are a sibling unit's addition landing in the same wave; a
module-level import of names that might not exist yet would make
`from tools.ingest import smartlead` fail before the wave finishes.
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from typing import Callable, Literal

from .provider import Account, Campaign, Event, Schedule, Step, Variant
from .ledger import Ledger
from .report import now_iso, write_report


# ══════════════════════════════════════════════════════════════════ constants

SMARTLEAD_BASE = "https://server.smartlead.ai/api/v1"
# Pro plan, per Luka's 2026-09-16 05:15 decision — see
# notes_for_next_specs.smartlead.plan in wp-specs.json. An env override lets
# a future plan swap change this without a code edit; `<= 0` means the plan
# has no ceiling (Unlimited Smart, design §1.4 row 29).
SMARTLEAD_LEAD_CAP = 30_000
# Smartlead's documented `lead_list` cap per POST /campaigns/{id}/leads.
# v1 (this module) sends exactly one lead per request — see `lead_body` —
# so this is honoured by construction; a later batching package raises the
# count toward this ceiling without touching this endpoint's shape.
LEAD_BATCH_MAX = 400
# §7 Q3 is unresolved: one third-party source claims a 20-key cap on
# `custom_fields` and we send ~25. NEVER truncate until `--smoke` measures
# the real behaviour against the live API.
CUSTOM_FIELD_CAP: int | None = None
# Cloudflare-adjacent infrastructure in front of vendor APIs has banned the
# bare `Python-urllib/3.x` UA before (the Instantly precedent); send a real
# product string on every call regardless.
USER_AGENT = "gtm-hub-dispatch/1.0"
CATEGORIES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "smartlead_categories.json")
# The exact analytics path is §7 Q12, unresolved by the docs. Try each in
# order on the first campaign a run touches; remember the winner.
ANALYTICS_PATHS = ("/campaigns/{id}/analytics", "/campaigns/{id}/statistics")

# The ONLY place a Smartlead status spelling lives in this repo — mirrors
# `preflight.STATUS_NAME`'s role for Instantly. `preflight.py` is never
# edited to learn one.
SMARTLEAD_STATUS = {
    "DRAFTED": "draft",
    "ACTIVE": "active",
    "PAUSED": "paused",
    # UNVERIFIED against the live API (design §1.4 row 21) — Smartlead's own
    # docs list it, but no run has actually observed a COMPLETED campaign.
    "COMPLETED": "completed",
    "STOPPED": "stopped",
    # ARCHIVED -> "stopped": both are permanent, non-sendable states on
    # Smartlead. The vendor's own word survives on Campaign.raw for anyone
    # who needs to tell the two apart later.
    "ARCHIVED": "stopped",
}

SMARTLEAD_EVENTS = {"EMAIL_SENT": "email_sent",
                    "EMAIL_REPLY": "reply_received", "EMAIL_REPLIED": "reply_received",
                    "LEAD_REPLIED": "reply_received",
                    "EMAIL_BOUNCE": "email_bounced", "EMAIL_BOUNCED": "email_bounced",
                    "LEAD_BOUNCED": "email_bounced",
                    "LEAD_UNSUBSCRIBED": "lead_unsubscribed"}

SMARTLEAD_IGNORED = ("FIRST_EMAIL_SENT", "EMAIL_OPEN", "EMAIL_LINK_CLICK",
                     "CAMPAIGN_STATUS_CHANGED", "UNTRACKED_REPLIES", "MANUAL_STEP_REACHED")

# `add_lead` promotes these OUT of custom_fields into Smartlead's own
# first-class lead fields (design §1.1 row 6). The tuple per key is every
# source key checked, in order, inside the lead's custom_variables/
# custom_fields dict — the first present non-empty one wins, and every
# listed key is removed from custom_fields regardless of which one matched.
PROMOTED_FIELDS = {"website": ("website", "company_domain", "domain"),
                   "location": ("location", "primary_location"),
                   "linkedin_profile": ("linkedin_profile", "linkedin", "linkedin_url"),
                   "phone_number": ("phone_number", "phone")}

# DS-4 (sales hook x magnet phase 1, F14/F15): the 3 per-lead body
# variables `lead_body` HTML-converts on the way out. `subject_1` stays
# raw (a subject line, never rendered as HTML). This is the ONE place HTML
# conversion happens for the sales per-lead path; `referrals.to_field`'s
# `'html'` branch delegates to `html_field` below rather than keeping its
# own copy, so the two per-lead paths (referrals, sales magnet) can never
# drift on how a plain-text body becomes the HTML Smartlead's compose
# window actually sends.
HTML_CUSTOM_FIELDS: frozenset[str] = frozenset({"email_1", "email_2", "email_3"})


def html_field(text: str) -> str:
    """A custom-field value as HTML. Render test 2026-10-08 (dev-referral/L2,
    read in Gmail via InboxKit): the value arrives with the correct
    text/plain part (paragraphs and line breaks kept, nothing escaped).
    `<p>` per paragraph, `<br>` per line, `&` and `<` escaped so Smartlead
    can paste the value into the HTML part as-is and it stays well-formed.
    Byte-identical to `referrals.to_field(text, 'html')`, which this
    function is now the one source of (referrals delegates to this)."""
    import html as html_mod
    paragraphs = re.split(r"\n\s*\n", str(text or "").strip())
    return "".join("<p>" + "<br>".join(html_mod.escape(line, quote=False)
                                       for line in p.split("\n")) + "</p>"
                   for p in paragraphs if p.strip())

SETTINGS_FIELDS = frozenset({"name", "send_as_plain_text", "track_settings",
    "stop_lead_settings", "unsubscribe_text", "add_unsubscribe_tag",
    "enable_ai_esp_matching", "follow_up_percentage", "client_id",
    "out_of_office_detection_settings", "ai_categorisation_options"})
# Smartlead's global lead category for an out-of-office reply
# (`GET /leads/fetch-categories`). In a campaign's `ai_categorisation_options`
# it is what turns on "Intelli-categorise replies using Smartlead's AI: Out Of
# Office" (Luka 2026-10-09, "turn it on"): written as `[6]`, read back as
# `[{"id": 6, "label": "Out Of Office"}]`. `autoReactivateOOO` only restarts a
# lead whose reply carries this category, so with the list empty every OOO
# reply ended the sequence (17 of them on 10-08/09, all COMPLETED, none
# categorised). `autoCategorizeOOO` is NOT this switch: Smartlead refuses it
# together with `autoReactivateOOO` (400 "mutually exclusive", 2026-10-08 and
# again 2026-10-10 on dev 4103561).
OOO_CATEGORY_ID = 6
# Smartlead's "Prioritise sending pattern": the share of a day's sends that
# goes to follow-ups; new leads get the rest first (help article 34). At 100,
# Smartlead's default, every due follow-up goes before any new lead (article
# 59). Luka 2026-10-12: "prioritize new leads", follow-ups move to other days.
# Set on the 15 production campaigns 2026-10-12, each read back, statuses and
# every other field unchanged.
FOLLOW_UP_PERCENTAGE = 30
SCHEDULE_FIELDS = frozenset({"timezone", "days_of_the_week", "start_hour", "end_hour",
    "min_time_btw_emails", "max_new_leads_per_day", "schedule_start_time"})
POOL_FIELDS = frozenset({"email_account_ids", "email_list", "senders"})

# Smartlead's own day-of-week numbering for `days_of_the_week`, per the
# official API reference (https://api.smartlead.ai/reference/
# update-campaign-schedule, fetched 2026-09-16): "Days of week to send
# (0=Sunday, 1=Monday, ..., 6=Saturday)", with the doc's own example
# `[1, 2, 3, 4, 5]` given for Monday-Friday. This is the DOCUMENTED
# convention, not one independently proven against a live send (§7 Q5's
# original concern) — but it is the only numbering Smartlead states in
# writing anywhere, it matches every schedule fixture already in this repo
# (`scheduler_cron_value.days: [1,2,3,4,5]`), and `_post_full_schedule`
# below now REQUIRES this key on any write with nothing to inherit it from,
# so a caller needs a real value, not just a domain to guess at. Weekdays
# only — this repo's standard sending window is Monday-Friday, never
# weekends.
SMARTLEAD_WEEKDAYS_MON_FRI: tuple[int, ...] = (1, 2, 3, 4, 5)


def _current_schedule_for_write(raw: dict) -> dict:
    """PURE: a live campaign's schedule, in the shape the WRITE endpoint
    (`POST /campaigns/{id}/schedule`, `SCHEDULE_FIELDS`' flat names) takes
    — translated from the shape the READ endpoint actually returns it in
    (`scheduler_cron_value.{tz,days,startHour,endHour}` plus top-level
    `min_time_btwn_emails`/`max_leads_per_day`, confirmed live 2026-09-15).
    Smartlead's read and write schemas for the same schedule disagree on
    every field name; this is the one place that gap is bridged, used only
    to build the base a partial patch is layered onto (`_post_full_schedule`)
    — never to populate `Campaign.schedule` for a judge (see
    `assemble_campaign`, which reads the live shape directly)."""
    cron = raw.get("scheduler_cron_value") or {}
    out: dict = {}
    if cron.get("tz") is not None:
        out["timezone"] = cron["tz"]
    if cron.get("days") is not None:
        out["days_of_the_week"] = cron["days"]
    if cron.get("startHour") is not None:
        out["start_hour"] = cron["startHour"]
    if cron.get("endHour") is not None:
        out["end_hour"] = cron["endHour"]
    if raw.get("min_time_btwn_emails") is not None:
        out["min_time_btw_emails"] = raw["min_time_btwn_emails"]
    if raw.get("max_leads_per_day") is not None:
        out["max_new_leads_per_day"] = raw["max_leads_per_day"]
    if raw.get("schedule_start_time") is not None:
        out["schedule_start_time"] = raw["schedule_start_time"]
    return out

_ALLOWED_WARMUP_FIELDS = frozenset({"warmup_enabled", "total_warmup_per_day",
                                    "daily_rampup", "reply_rate_percentage"})


# ══════════════════════════════════════════════════════════════════ exceptions

# Server errors a GET retries with backoff (a write never retries them).
RETRY_GET_STATUSES = frozenset({500, 502, 503, 504})

# A 2xx non-JSON body on one of these means the write landed (see
# `SmartleadProvider._parse_body`); on a GET it is an error.
WRITE_METHODS = frozenset({"POST", "PATCH", "PUT", "DELETE"})


class SmartleadError(RuntimeError):
    """Raised on any non-429 HTTP error, and on a write whose read-back
    proves it did not actually take. Every message here is built through
    `redact()` — a built URL is never named in the raw."""


class SmartleadRenameUnsupported(NotImplementedError):
    """§7 Q1 came back "no rename endpoint": the best-documented rename path
    (`POST .../settings {"name": ...}`) 2xx'd but the read-back name did not
    change. `campaign_reconcile`'s create+orphan fallback (WP12) is the
    documented way around this — never report a rename as succeeded on the
    strength of a 2xx alone."""


class SmartleadCreateIncomplete(SmartleadError):
    """`create_campaign()`'s five-call sequence left something unverified.
    `campaign_id` is always set (the campaign DOES exist, just not
    correctly) and `problems` lists every field that failed its read-back —
    WP12's `check:incomplete_build` needs both, never a bare failure."""

    def __init__(self, campaign_id: str, problems: list[str]) -> None:
        self.campaign_id = campaign_id
        self.problems = list(problems)
        super().__init__(
            f"smartlead campaign {campaign_id} incomplete: {'; '.join(problems)}"
        )


# ══════════════════════════════════════════════════════════ pure functions

def redact(url: str) -> str:
    """Replace the `api_key` query-parameter value with a literal '***'
    wherever it appears. Safe on a URL with no `api_key` param (returned
    unchanged) and on a bare path with no query string at all. A direct
    regex substitution on purpose, not a parse/rebuild through
    `urlencode` — re-encoding would turn '***' into '%2A%2A%2A' and this
    function's whole job is to leave an unambiguous, grep-able '***' behind
    wherever a key used to be."""
    return re.sub(r"([?&]api_key=)[^&]*", r"\1***", url)


def status_word(raw) -> str:
    """Case- and space-insensitive lookup into `SMARTLEAD_STATUS`. None, a
    non-string, or a spelling Smartlead hasn't documented all read the same
    way: "unknown" — never a guessed default status."""
    if not isinstance(raw, str):
        return "unknown"
    key = re.sub(r"\s+", "", raw).upper()
    return SMARTLEAD_STATUS.get(key, "unknown")


def to_smartlead_delays(after: list[int]) -> list[int]:
    """Ours (`after[i]` = days to wait AFTER step i, last step 0) into
    Smartlead's (`before[i]` = days to wait BEFORE step i, from the
    previous step; `before[0]` is always 0 since nothing precedes step 1).
    `[] -> []`; `[3, 5, 0] -> [0, 3, 5]`; `[3, 3, 3, 0] -> [0, 3, 3, 3]`;
    `[0] -> [0]`.

    The round trip with `from_smartlead_delays` is exact only because we
    always write `before[0] = 0` — a campaign created outside our tooling
    with a non-zero first delay loses that value on read. That is
    deliberate: our sequences never wait before step 1."""
    if not after:
        return []
    return [0] + list(after[:-1])


def from_smartlead_delays(before: list[int]) -> list[int]:
    """The exact inverse of `to_smartlead_delays`. `[] -> []`;
    `[0, 3, 5] -> [3, 5, 0]`; `[0] -> [0]`. See that function's docstring
    for the one-directional information loss this pair deliberately
    accepts."""
    if not before:
        return []
    return list(before[1:]) + [0]


def _bcc_values(raw) -> tuple[str, ...]:
    """A list passes through, dropping falsy entries; a string is split on
    commas with each part stripped; `None`/absent -> `()`. Shared by
    `assemble_campaign` (campaign BCC = intersection over these) and
    `to_account` (one mailbox's own BCC list)."""
    if raw is None:
        return ()
    if isinstance(raw, str):
        return tuple(p.strip() for p in raw.split(",") if p.strip())
    if isinstance(raw, (list, tuple)):
        return tuple(v for v in raw if v)
    return ()


def assemble_campaign(camp: dict, sequences: list[dict], assigned: list[dict]) -> Campaign:
    """PURE: the four reads (`camp`, `sequences`, `assigned` accounts, each
    account's own `bcc`) folded into one `Campaign`. Never trusts list
    order — `sequences` is sorted by `seq_number` ascending before anything
    else happens, because the fixture that drives this deliberately arrives
    out of order."""
    cid = str(camp.get("id") or "")
    name = camp.get("name")
    status = status_word(camp.get("status"))

    ordered = sorted(sequences, key=lambda s: int(s.get("seq_number") or 0))
    before = [int((s.get("seq_delay_details") or {}).get("delay_in_days") or 0)
             for s in ordered]
    after = from_smartlead_delays(before)

    steps: list[Step] = []
    for i, s in enumerate(ordered):
        variants_raw = s.get("sequence_variants") or []
        if variants_raw:
            variants = tuple(
                # Variant.disabled is ALWAYS False off Smartlead — a
                # disabled variant has no known Smartlead representation (an
                # open question adjacent to §7) and `set_sequence` never
                # attempts to write it.
                Variant(subject=v.get("subject") or "", body=v.get("email_body") or "", disabled=False)
                for v in variants_raw
            )
        else:
            variants = (Variant(subject=s.get("subject") or "", body=s.get("email_body") or "", disabled=False),)
        delay = after[i] if i < len(after) else 0
        steps.append(Step(delay_after_days=delay, variants=variants))

    senders: list[str] = []
    seen: set[str] = set()
    for acct in assigned:
        email = (acct.get("from_email") or acct.get("email") or acct.get("username") or "").strip().lower()
        if email and email not in seen:
            seen.add(email)
            senders.append(email)

    # BCC is the INTERSECTION of every assigned sender's bcc list, NOT the
    # union (design §1.3 row 14): a campaign "has BCC" iff EVERY assigned
    # sender carries luka+crm@riverwelldata.com. Empty `assigned` -> () — never
    # "everything" — so a pool-less campaign correctly fails the check.
    # Values are carried VERBATIM (never lowercased/stripped) because
    # `preflight`'s BCC check is an exact membership test.
    if assigned:
        bcc_sets = [set(_bcc_values(a.get("bcc"))) for a in assigned]
        bcc = tuple(sorted(set.intersection(*bcc_sets))) if bcc_sets else ()
    else:
        bcc = ()

    track = camp.get("track_settings") or []
    link_tracking = not any(t in track for t in ("DONT_LINK_CLICK", "DONT_TRACK_LINK_CLICK"))
    open_tracking = not any(t in track for t in ("DONT_EMAIL_OPEN", "DONT_TRACK_EMAIL_OPEN"))

    # Confirmed live 2026-09-15 against a real campaign: `GET
    # /campaigns/{id}` nests the schedule under `scheduler_cron_value`
    # (`tz`/`days`/`startHour`/`endHour`), never the flat `timezone`/
    # `days_of_the_week`/`start_hour`/`end_hour` keys this used to look
    # for — which left `Campaign.schedule` silently `None` for every real
    # campaign. The WRITE endpoint (`_current_schedule_for_write`) still
    # takes the flat names; Smartlead's read and write shapes for the same
    # data disagree, which is Smartlead's inconsistency, not ours. The
    # flat keys are kept as a fallback so a fixture or future response
    # shaped either way still parses.
    cron = camp.get("scheduler_cron_value") or {}
    schedule = None
    if cron or any(k in camp for k in ("timezone", "days_of_the_week", "start_hour", "end_hour")):
        schedule = Schedule(
            timezone=cron.get("tz", camp.get("timezone")),
            days=tuple(sorted(int(d) for d in (cron.get("days") or camp.get("days_of_the_week") or []))),
            start=cron.get("startHour", camp.get("start_hour")),
            end=cron.get("endHour", camp.get("end_hour")),
            raw=camp,
        )

    return Campaign(
        id=cid,
        name=name,
        status=status,
        steps=tuple(steps),
        senders=tuple(senders),
        bcc=bcc,
        text_only=bool(camp.get("send_as_plain_text")),
        unsubscribe_header=bool(camp.get("add_unsubscribe_tag") or camp.get("unsubscribe_text")),
        link_tracking=link_tracking,
        open_tracking=open_tracking,
        schedule=schedule,
        raw={**camp, "sequences": sequences, "email_accounts": assigned},
    )


def enrich_warmup(raw: dict, warmup: dict | None, *, today: "date | None" = None) -> dict | None:
    """PURE. The live `GET /email-accounts/{id}/warmup-stats` body carries
    counts and `stats_by_date` only — no `days_in_warmup`, no
    `warmup_reputation` (verified 2026-09-18 on the pilot mailboxes: every
    account read `days=None` and the pool would never have admitted anyone).
    Both live on the account row instead, under `warmup_details`:
    `warmup_created_at` (when Smartlead switched warm-up on) and
    `warmup_reputation` ('0%' at first). Fill them in when the stats body
    lacks them so `fleet.warmup_ready` measures real days. Never overrides a
    value the stats body already carries; leaves `{'error': ...}` alone."""
    if warmup is None or "error" in (warmup or {}):
        return warmup
    out = dict(warmup)
    details = (raw or {}).get("warmup_details") or {}
    if out.get("days_in_warmup") in (None, ""):
        created = details.get("warmup_created_at") or (raw or {}).get("created_at")
        if created:
            try:
                start = datetime.fromisoformat(str(created).replace("Z", "+00:00")).date()
                ref = today or datetime.now(timezone.utc).date()
                out["days_in_warmup"] = max(0, (ref - start).days)
            except ValueError:
                pass
    if out.get("warmup_reputation") in (None, "") and details.get("warmup_reputation") not in (None, ""):
        out["warmup_reputation"] = details["warmup_reputation"]
    return out


def to_account(raw: dict, warmup: dict | None = None) -> Account:
    """PURE remap of one Smartlead `/email-accounts/` row (plus its own
    warmup-stats body, when fetched) into our `Account`."""
    email = (raw.get("from_email") or raw.get("email") or raw.get("username") or "").strip().lower()
    first, last = raw.get("first_name"), raw.get("last_name")
    # An EMPTY from_name reads as None; a bare local part like "sales"
    # reads as "sales" — judge_campaign's sender-name sub-check (design
    # §2.3) tests exactly these two shapes. `first_name`/`last_name` never
    # appear in any documented Smartlead account shape (verified 2026-09-17
    # — see `fleet.credentials_body`'s docstring); Smartlead's own field is
    # the single `from_name` string, which `credentials_body` now sends and
    # `to_account` must read back. Older fixtures built around a first/last
    # pair keep working unchanged — that shape wins when present, `from_name`
    # is only the fallback.
    from_name = " ".join(x for x in (first, last) if x).strip() or None
    if not from_name:
        explicit = raw.get("from_name")
        if isinstance(explicit, str) and explicit.strip():
            from_name = explicit.strip()

    daily_limit = 0
    for key in ("max_email_per_day", "message_per_day"):
        val = raw.get(key)
        if val is not None:
            try:
                daily_limit = int(val)
                break
            except (TypeError, ValueError):
                continue

    warmup_status = raw.get("warmup_status")
    if warmup_status is None:
        warmup_status = (raw.get("warmup_details") or {}).get("status")
    warmed = warmup_status in ("ACTIVE", "active", True, 1)

    healthy = not bool(raw.get("is_suspended"))
    # **Fixed 2026-09-18 (live pilot verification, `fleet bcc --apply`
    # against 8 real Google mailboxes)** — the live `GET /email-accounts/`
    # row does NOT carry a `bcc` key at all; the field is spelled
    # `bcc_email` on read (confirmed live: `luka@getnairon.com`'s raw row
    # carried `"bcc_email": "crm@naironai.com"` right after
    # `set_account_bcc` wrote it, with no `bcc` key present anywhere on
    # the row). The WRITE side is genuinely `bcc` (both `/email-accounts/
    # save` and the dedicated `/email-accounts/{id}` update route document
    # and accept it under that name) — this is a read/write field-name
    # split, not a fixture error; every existing fixture in this repo
    # happens to use `bcc` for both directions, which is why this went
    # unnoticed until a real GET was read. `bcc` still wins when present
    # (keeps every existing fixture/test working unchanged), `bcc_email`
    # is the fallback for the shape the live API actually returns.
    bcc_raw = raw.get("bcc")
    if bcc_raw is None:
        bcc_raw = raw.get("bcc_email")
    bcc = _bcc_values(bcc_raw)

    return Account(
        email=email,
        from_name=from_name,
        healthy=healthy,
        daily_limit=daily_limit,
        warmed=warmed,
        bcc=bcc,
        # warmup_reputation / days_in_warmup ride here for WP13's pool rule.
        raw={**raw, "warmup_stats": warmup or {}},
    )


def lead_body(lead: dict, settings: dict | None = None) -> dict:
    """PURE: the whole POST body for `/campaigns/{id}/leads` — exactly one
    lead object in `lead_list` (v1 stays one-lead-per-request; see
    LEAD_BATCH_MAX's docstring) plus the settings block that keeps
    Smartlead's own duplicate refusal armed as the SAFETY NET behind
    `campaigns_holding`, never as the check (design §1.1 row 5).

    `custom_variables` (or an already-named `custom_fields`) is the source
    of `custom_fields`; PROMOTED_FIELDS then pulls website/location/
    linkedin_profile/phone_number OUT of it into first-class Smartlead lead
    fields (design §1.1 row 6), removing every listed source key regardless
    of which one matched. Remaining values are coerced to scalars. NEVER
    truncated at any key count — CUSTOM_FIELD_CAP stays None until --smoke
    answers §7 Q3."""
    obj: dict = {}
    for key in ("email", "first_name", "last_name", "company_name"):
        val = lead.get(key)
        if val not in (None, ""):
            obj[key] = val

    custom = dict(lead.get("custom_variables") or lead.get("custom_fields") or {})

    for target, sources in PROMOTED_FIELDS.items():
        value = None
        for src in sources:
            candidate = custom.get(src)
            if candidate not in (None, ""):
                value = candidate
                break
        if value is not None:
            obj[target] = value
        for src in sources:
            custom.pop(src, None)

    # DS-4: the sales per-lead body fields go through `html_field`;
    # `subject_1` (and every other custom key) stays exactly as given.
    # Runs on whatever is already in `custom` after PROMOTED_FIELDS has
    # pulled its keys out, so it never touches a promoted field by
    # accident even if a caller named one `email_1`/`email_2`/`email_3`
    # (none of PROMOTED_FIELDS's targets collide with HTML_CUSTOM_FIELDS).
    # Riverwell sellers (2026-11-13): a lead carrying `html_ready: True`
    # already holds HTML in these fields (the body through `html_field`,
    # then the HTML signature); converting again would escape the
    # signature's tags. No other caller sets the key, so nothing else changes.
    if not lead.get("html_ready"):
        for key in HTML_CUSTOM_FIELDS:
            if custom.get(key) not in (None, ""):
                custom[key] = html_field(custom[key])

    coerced: dict = {}
    for k, v in custom.items():
        if v is None or isinstance(v, (str, int, float, bool)):
            coerced[k] = v
        else:
            coerced[k] = str(v)
    obj["custom_fields"] = coerced

    lead_list = [obj]
    assert len(lead_list) <= LEAD_BATCH_MAX

    default_settings = {"ignore_global_block_list": False,
                        "ignore_unsubscribe_list": False,
                        "ignore_duplicate_leads_in_other_campaign": False}
    return {"lead_list": lead_list, "settings": {**default_settings, **(settings or {})}}


def route_patch(patch: dict) -> dict[str, dict]:
    """PURE: splits one patch dict across the three Smartlead endpoints.
    Always returns all three keys (possibly empty) so a caller can iterate
    them in a fixed order. An unrecognised field raises `ValueError` naming
    it — never guess an endpoint for a field nobody mapped."""
    buckets: dict[str, dict] = {"settings": {}, "schedule": {}, "email-accounts": {}}
    for key, value in patch.items():
        if key in SETTINGS_FIELDS:
            buckets["settings"][key] = value
        elif key in SCHEDULE_FIELDS:
            buckets["schedule"][key] = value
        elif key in POOL_FIELDS:
            buckets["email-accounts"][key] = value
        else:
            raise ValueError(f"route_patch: unrecognised field {key!r} — no endpoint mapped for it")
    return buckets


def _write_verified(desired, actual) -> bool:
    """PURE: did a written field's read-back value actually match what was
    sent? Never truthiness (`bool(x) != bool(y)`) — that passes any two
    truthy values regardless of whether they're EQUAL, which is exactly
    how `rename_campaign`'s same route (`POST .../settings {"name": ...}`)
    used to report a rename as verified when the old name and the new name
    were merely both non-empty strings. A list/tuple (`track_settings`,
    `days_of_the_week`) compares as an unordered set of string-cast values
    — field order is never semantically meaningful for anything this
    module writes. Everything else compares by `==` first, falling back to
    a string-cast comparison so an int sent and a numeric string read back
    (or a bool sent and a 0/1 read back) still counts as verified without
    ever treating two merely-truthy-but-different values as a match."""
    if isinstance(desired, dict):
        # A nested settings object (`out_of_office_detection_settings`):
        # every key we sent must read back; keys we never sent (Smartlead's
        # own `reactivateOOOwithDelay: null`) don't count against it.
        return isinstance(actual, dict) and all(
            _write_verified(v, actual.get(k)) for k, v in desired.items())
    if isinstance(desired, (list, tuple)) or isinstance(actual, (list, tuple)):
        # `ai_categorisation_options` is written as ids (`[6]`) and read back
        # as objects (`[{"id": 6, "label": "Out Of Office"}]`): an object
        # compares by its `id`.
        def _key(v):
            return str(v.get("id")) if isinstance(v, dict) else str(v)
        return {_key(v) for v in (desired or [])} == {_key(v) for v in (actual or [])}
    if desired == actual:
        return True
    return str(desired) == str(actual)


def analytics_row(campaign: Campaign, raw: dict) -> dict:
    """PURE: one row of `SmartleadProvider.analytics()`. Carries the two
    Instantly-overlap keys (`leads_count`, `contacted_count`) alongside the
    Smartlead-native names so `preflight.fetch_lead_cap` and
    `instantly_leads_cleanup` work unmodified on either provider."""
    stats = raw.get("campaign_lead_stats") or {}
    sent = raw.get("sent_count") or 0
    return {
        "campaign_id": campaign.id,
        "campaign_name": campaign.name,
        "sent_count": sent,
        "open_count": raw.get("open_count") or 0,
        "reply_count": raw.get("reply_count") or 0,
        "bounce_count": raw.get("bounce_count") or 0,
        "unsubscribed_count": raw.get("unsubscribed_count") or 0,
        "campaign_lead_stats": stats,
        "leads_count": stats.get("total") or 0,
        "contacted_count": raw.get("unique_sent_count") or sent,
    }


def webhook_digest(secret: str, raw_body: bytes | str) -> str:
    """`hmac.new(secret, raw_body, sha256).hexdigest()`. If `raw_body`
    arrives as `str` it is encoded utf-8 first — but the Lambda must pass
    the EXACT bytes it received off the wire and never
    `json.dumps(json.loads(body))` first, which re-serialises and changes
    the bytes the signature was computed over."""
    if isinstance(raw_body, str):
        raw_body = raw_body.encode("utf-8")
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def load_categories(path: str | None = None) -> dict[str, str]:
    """Reads `CATEGORIES_PATH` (or `path`): the `categories` object when
    present, else the top level; keys starting with `_` are ignored.
    Returns `{category_name.strip().lower(): our_event_name}`. A missing or
    unreadable file returns `{}` — every category then maps to None, a
    refusal, never a guess."""
    target = path or CATEGORIES_PATH
    try:
        with open(target, "r") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    source = data.get("categories") if isinstance(data, dict) and "categories" in data else data
    if not isinstance(source, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in source.items():
        if not isinstance(key, str) or key.startswith("_"):
            continue
        if isinstance(value, str):
            out[key.strip().lower()] = value
    return out


# Who an event is about, best address first. `sl_lead_email` is the address
# the lead was ENROLLED under (Smartlead help, "Threaded Replies": "original
# email address"), and `leadCorrespondence.targetLeadEmail` says the same.
# `to_email` on an EMAIL_REPLY is whoever actually replied ("the lead that
# replies OR alias"), so it differs whenever someone answers from another
# address. Reading `to_email` first lost two of the first eight replies
# (2026-10-06/07: Sharee Covington, Kathleen Tandy; audit finding #5). The
# live EMAIL_REPLY payload carries no `lead_email` at all; it stays in the
# list for the documented shapes that do.
IDENTITY_FIELDS = ("sl_lead_email", "leadCorrespondence.targetLeadEmail", "lead_email", "to_email")
# LEAD_UNSUBSCRIBED never reads `to_email` (design §2.5: it is the wrong
# person for an unsubscribe event).
UNSUBSCRIBE_IDENTITY_FIELDS = ("sl_lead_email", "leadCorrespondence.targetLeadEmail", "lead_email")


def _field(payload: dict, path: str):
    node = payload
    for part in path.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node


def identity_emails(payload: dict) -> list[str]:
    """Every distinct address that may name this event's person, best
    first, lowercased. The caller tries them in order and stops at the
    first one Attio holds."""
    name = str(payload.get("event_type") or payload.get("event") or payload.get("type") or "")
    fields = (UNSUBSCRIBE_IDENTITY_FIELDS if name.strip().upper() == "LEAD_UNSUBSCRIBED"
              else IDENTITY_FIELDS)
    out: list[str] = []
    for path in fields:
        value = _field(payload, path)
        if isinstance(value, str) and value.strip() and value.strip().lower() not in out:
            out.append(value.strip().lower())
    return out


def enrollment_keys(payload: dict, our_name: str) -> dict:
    """The Smartlead keys an event carries for its enrollment row
    (finding #10): `smartlead_lead_id` from `sl_email_lead_id`, and, on a
    send or a reply only (the two payloads whose fields are documented),
    `sending_inbox` (our mailbox) and `step_reached` (the sequence step, as
    text: the attribute is text, the LinkedIn mirror writes 'm2' into it).
    Raw values only; `events.apply_event` decides whether to write them."""
    keys: dict = {}
    lead_id = payload.get("sl_email_lead_id")
    if lead_id not in (None, ""):
        keys["smartlead_lead_id"] = str(lead_id)
    if our_name in ("email_sent", "reply_received"):
        inbox = payload.get("sl_senders_mailbox") or payload.get("from_email")
        if isinstance(inbox, str) and inbox.strip():
            keys["sending_inbox"] = inbox.strip().lower()
        try:
            step = int(payload.get("sequence_number"))
        except (TypeError, ValueError):
            step = 0
        if step > 0:
            keys["step_reached"] = str(step)
    return keys


def to_event(payload: dict, headers: dict | None = None,
            categories: dict[str, str] | None = None) -> Event | None:
    """PURE: the §2.5 table. `categories` defaults to `load_categories()`
    (a fresh disk read) so this stays callable with fixtures alone; the
    instance method passes `self._categories`, loaded once at construction."""
    categories = categories if categories is not None else load_categories()
    name = str(payload.get("event_type") or payload.get("event") or payload.get("type") or "").strip().upper()

    if name in SMARTLEAD_IGNORED:
        # FIRST_EMAIL_SENT is in this tuple and gets its own note: it is
        # NEVER produced as an event because EMAIL_SENT and
        # FIRST_EMAIL_SENT both fire on step 1 and would double-count
        # `emails_sent` — the refusal is enforced HERE in code, not only in
        # whatever webhook subscription WP14 sets up, because a dashboard
        # lets anyone re-add a subscription in two clicks. EMAIL_OPEN /
        # EMAIL_LINK_CLICK are ignored because tracking is off by policy;
        # CAMPAIGN_STATUS_CHANGED only ever refreshes a cached campaign
        # status elsewhere and never closes an enrollment; UNTRACKED_REPLIES
        # and MANUAL_STEP_REACHED carry no action of ours.
        return None

    interest: str | None = None
    if name == "LEAD_CATEGORY_UPDATED":
        raw_category = (payload.get("lead_category") or payload.get("category")
                        or payload.get("lead_category_name") or payload.get("category_name") or "")
        our_name = categories.get(str(raw_category).strip().lower())
        # An unmapped category returns None — the caller logs
        # events:ignored_event, never a guess.
        if not our_name:
            return None
        interest = str(raw_category)
    else:
        our_name = SMARTLEAD_EVENTS.get(name)
        if our_name is None:
            return None

    # Identity: the enrolled address first (`IDENTITY_FIELDS`); `to_email`
    # only as the last fallback, and never for LEAD_UNSUBSCRIBED. The rest
    # of the list rides to events.py through `identity_emails`.
    candidates = identity_emails(payload)
    email = candidates[0] if candidates else None

    cid = payload.get("campaign_id")
    if cid is None:
        campaign = payload.get("campaign")
        cid = campaign.get("id") if isinstance(campaign, dict) else None
    campaign_id = str(cid) if cid is not None else None

    event_id = None
    if headers:
        lowered = {str(k).lower(): v for k, v in headers.items()}
        event_id = lowered.get("x-request-id")
    if not event_id:
        event_id = payload.get("id") or payload.get("event_id") or payload.get("uuid") or None

    # EMAIL_BOUNCE payload field names are §7 Q11 and UNKNOWN: only the
    # event NAME is mapped here, never a field mapping for
    # `email_verification` — that belongs to the fixture-driven handler in
    # events.py once a real bounce payload is seen.
    #
    # There is NO campaign_completed source on Smartlead (design §2.6):
    # this function never produces it. The deterministic sweep that closes
    # that gap is `tools/ingest/sweep_completed.py`, WP14, out of scope here.

    return Event(name=our_name, email=email, campaign_id=campaign_id,
                event_id=event_id, interest=interest, raw=payload)


def _campaign_ids_from_lead(obj) -> set[str]:
    """Walks every documented Smartlead lead-membership shape and returns
    the campaign ids found on it. Response shape is §7 Q2 and UNRESOLVED,
    so this parses everything defensively: a bare dict, a bare list, or
    `{"data": [...]}`. Never assume a single-campaign response is a
    complete membership list — that assumption is exactly what would make
    the cross-lane exclusion silently under-count.
    # --smoke (§7 Q2) answered: <fill in>
    """
    ids: set[str] = set()
    if obj is None:
        return ids
    if isinstance(obj, dict) and isinstance(obj.get("data"), list):
        for row in obj["data"]:
            ids |= _campaign_ids_from_lead(row)
        return ids
    rows = obj if isinstance(obj, list) else [obj]
    for row in rows:
        if not isinstance(row, dict):
            continue
        cid = row.get("campaign_id")
        if cid is not None:
            ids.add(str(cid))
        for entry in row.get("campaign_lead_map") or []:
            if isinstance(entry, dict) and entry.get("campaign_id") is not None:
                ids.add(str(entry["campaign_id"]))
        for entry in row.get("campaigns") or []:
            if isinstance(entry, dict) and entry.get("id") is not None:
                ids.add(str(entry["id"]))
        for entry in row.get("lead_campaign_data") or []:
            if isinstance(entry, dict) and entry.get("campaign_id") is not None:
                ids.add(str(entry["campaign_id"]))
    return ids


def _lead_row_from_response(obj) -> dict | None:
    """Defensive extraction of the single lead row out of `GET
    /leads/?email=` — the same shape uncertainty as `_campaign_ids_from_lead`.
    Shared by `_lead_id_from_response` and `_custom_fields_landed` so both
    read the identical row rather than re-deriving the shape twice."""
    if obj is None:
        return None
    if isinstance(obj, dict) and isinstance(obj.get("data"), list):
        obj = obj["data"][0] if obj["data"] else None
    elif isinstance(obj, list):
        obj = obj[0] if obj else None
    return obj if isinstance(obj, dict) else None


def _lead_id_from_response(obj):
    """Defensive extraction of a single lead id out of `GET /leads/?email=`,
    the same shape uncertainty as `_campaign_ids_from_lead`."""
    row = _lead_row_from_response(obj)
    if row is None:
        return None
    lid = row.get("id") or row.get("lead_id")
    return str(lid) if lid is not None else None


def _lead_status_for_campaign(row: dict, cid) -> str | None:
    """A row off `GET /campaigns/{id}/leads` (a per-campaign list, one row
    per lead already scoped to `cid`) or, defensively, a row off the
    per-email `campaign_lead_map` shape `_campaign_ids_from_lead` already
    walks: this campaign's own status for that lead, upper-cased, or
    `None` when it carries none at all. Never guesses a status from
    another campaign's entry on the same lead."""
    if not isinstance(row, dict):
        return None
    for entry in row.get("campaign_lead_map") or []:
        if isinstance(entry, dict) and str(entry.get("campaign_id")) == str(cid):
            status = entry.get("status")
            if status:
                return str(status).upper()
    status = row.get("status") or row.get("lead_status")
    return str(status).upper() if status else None


def _custom_fields_landed(obj) -> int | None:
    """PURE: how many `custom_fields` keys are actually on a lead's
    read-back row out of `GET /leads/?email=`, or `None` when the row
    (or a `custom_fields` object on it) isn't present at all — distinct
    from `0`, which means the row came back with an explicitly empty
    `custom_fields`. §7 Q3 can only be answered by counting this, never
    by an `add_lead` 2xx/`upload_count` alone: Smartlead reports
    `upload_count: 1` whether it stored every key or silently dropped
    some of them."""
    row = _lead_row_from_response(obj)
    if row is None:
        return None
    fields = row.get("custom_fields")
    if not isinstance(fields, dict):
        return None
    return len(fields)


def _add_lead_ok(resp) -> bool:
    """Parses an `add_lead` response defensively and returns True only when
    the lead actually landed — a push that returned 2xx but was refused
    (already in the campaign, invalid, unsubscribed) must read False so
    dispatch never records a push that did not happen."""
    if not isinstance(resp, dict):
        return False
    upload = resp.get("upload_count")
    if upload is not None:
        return int(upload) > 0
    total = resp.get("total_leads")
    if total is not None:
        return int(total) > 0
    refused = (resp.get("already_added_to_campaign") or 0) + \
             (resp.get("invalid_emails") or 0) + (resp.get("unsubscribed_leads") or 0)
    if refused:
        return False
    return False


def _retry_after_seconds(headers) -> int | None:
    if not headers:
        return None
    value = headers.get("Retry-After")
    if value is None:
        value = headers.get("retry-after")
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _variant_label(index: int) -> str:
    """`0 -> "A"`, `1 -> "B"`, ... `25 -> "Z"`. No live sequence has ever
    needed a 27th variant; if one does, this raises rather than silently
    emitting a wrong/blank label."""
    if not (0 <= index < 26):
        raise ValueError(f"_variant_label: index {index} has no A-Z label")
    return chr(ord("A") + index)


def sequence_ids(raw_sequences: list[dict]) -> list[tuple]:
    """PURE: `[(step_id, (variant_id, ...)), ...]` in `seq_number` order,
    read off a live `GET /campaigns/{id}/sequences` body — what
    `set_sequence(..., ids=...)` needs to edit a running campaign IN PLACE.
    A single-variant step has `()` for its variants."""
    ordered = sorted(raw_sequences or [], key=lambda s: int(s.get("seq_number") or 0))
    return [(s.get("id"), tuple(v.get("id") for v in (s.get("sequence_variants") or [])))
            for s in ordered]


def _build_sequences_payload(steps: list[Step], before: list[int],
                             ids: list[tuple] | None = None) -> list[dict]:
    """Shared by `create_campaign` and `set_sequence`: the exact request
    shape for `POST /campaigns/{id}/sequences`, PROVEN live against the
    real API on 2026-09-15 (`tools/ingest/runs/2026-09-15-smartlead-variant-probe.json`
    — every request and response body from that probe, verbatim).

    A single-variant step keeps the old top-level shape: `seq_number`,
    `seq_delay_details`, `subject`, `email_body` — no `seq_variants` key.
    A multi-variant step instead carries `variant_distribution_type:
    "MANUAL_EQUAL"` and a `seq_variants` list, one dict per variant in
    order (`{"subject", "email_body", "variant_label"}`, labelled A, B,
    C... by position — never derived from anything on `Variant` itself,
    which has no label field) and NO top-level `subject`/`email_body` on
    that step. Mixed single- and multi-variant steps in one request are
    fine — the probe's 3-step request (2 variants / 3 variants / 1
    variant) 200'd whole. A follow-up variant's subject is commonly empty
    (`""`) and is sent verbatim, never defaulted to anything else. Plain
    text bodies round-trip unchanged (no `<p>` wrapping observed).

    The earlier 09-15 probe that raised `ValueError` here tried
    `sequence_variants` (the READ-side field name) and a bare
    `variant_label` at the top level — both 400'd. The two names are NOT
    interchangeable: this function writes `seq_variants`; the GET response
    (`assemble_campaign`, below) reads the variants back under the
    DIFFERENT name `sequence_variants`. That asymmetry is a Smartlead
    inconsistency, not a bug in either direction here — re-posting a
    step's own returned `id`s with this same `seq_variants` shape updates
    it in place (also proven in the probe's update-round-trip attempt).

    Variant.disabled is NEVER written — same reasoning as the read side in
    `assemble_campaign`: a disabled variant has no known Smartlead
    representation.

    `ids` (from `sequence_ids`) edits a live campaign IN PLACE: each step
    carries its own `id` and each variant its own `id`, so leads already
    part-way through keep their step and A/B stats keep their variant.
    Proven on dev 4102459 (2026-10-09, scratch `variant_id_probe`): step
    and variant ids both survive a text change. Without ids Smartlead
    makes new variant rows (the 2026-09-15 probe: 7697787 -> 7697792).
    `ids` must match `steps` one for one (step count, variant count per
    step) or this raises — an in-place edit never changes the shape."""
    if ids is not None:
        shape = [len(s.variants) if len(s.variants) > 1 else 0 for s in steps]
        have = [len(v) for _sid, v in ids]
        if len(ids) != len(steps) or shape != have:
            raise ValueError(f"_build_sequences_payload: ids shape {have} does not match "
                             f"the steps {shape}; an in-place edit never changes the shape")
    payload = []
    for i, step in enumerate(steps):
        entry = {
            "seq_number": i + 1,
            "seq_delay_details": {"delay_in_days": before[i]},
        }
        if ids is not None:
            entry["id"] = ids[i][0]
        if len(step.variants) > 1:
            entry["variant_distribution_type"] = "MANUAL_EQUAL"
            entry["seq_variants"] = [
                {
                    **({"id": ids[i][1][j]} if ids is not None else {}),
                    "subject": v.subject,
                    "email_body": v.body,
                    "variant_label": _variant_label(j),
                }
                for j, v in enumerate(step.variants)
            ]
        else:
            top = step.variants[0] if step.variants else Variant()
            entry["subject"] = top.subject
            entry["email_body"] = top.body
        payload.append(entry)
    return payload


# ══════════════════════════════════════════════════════════════════ the client

class SmartleadProvider:
    """The whole `SendingProvider` surface against Smartlead. Same dry-run
    posture as `InstantlyProvider`: no key or dry run, and every push is
    counted, not sent. Reads run in dry run too (the Instantly precedent) —
    only writes are gated on `dry_run or not self.api_key`."""

    name = "smartlead"
    # An email provider sends no LinkedIn invitations, and `analytics_row`
    # carries no invitations field, so dispatch's end-of-run invitations
    # count skips this provider instead of a second full analytics scan
    # (1 + one GET per campaign, 59 campaigns on 2026-10-12) that could only
    # ever find nothing. The lead cap stays the one analytics read per run.
    # True restores the old second read.
    reports_invitations = False

    def __init__(self, api_key: str | None = None, dry_run: bool = True, logger=None,
                base_url: str = SMARTLEAD_BASE, max_retries: int = 6, sleep=time.sleep) -> None:
        # `is not None`, not `or`: an explicit empty string means "no key,
        # don't fall back to the environment" — this is what makes the
        # sibling test unit's no-network tests honest even when
        # SMARTLEAD_API_KEY is set in the shell.
        self.api_key = api_key if api_key is not None else os.environ.get("SMARTLEAD_API_KEY")
        self.dry_run = dry_run
        self.logger = logger
        self.base_url = base_url
        self.max_retries = max_retries
        self._sleep = sleep
        self.pushes_skipped = 0
        self.reactivations = 0
        self._campaign_cache: dict[str, Campaign | None] = {}
        # Keyed by the `warmup_stats` a fetch was made with — NOT a single
        # shared cache. A `warmup_stats=False` fetch omits every account's
        # warmup data; caching it under one key regardless of the flag
        # meant a later `accounts(warmup_stats=True)` call could silently
        # be served that no-warmup snapshot instead of ever making the
        # per-account warmup-stats calls it asked for.
        self._accounts_cache: dict[bool, dict[str, Account]] = {}
        self._analytics_path: str | None = None
        self._rate_limit_headers: list[dict] = []
        # Run-report facts (speed-up 2026-10-16, contract C2), read by
        # dispatch into its report: `throttled` counts the 429s this client
        # retried and then got through (a call that still failed raised and
        # is not counted here); `ratelimit_min_remaining` is the lowest
        # `x-ratelimit-remaining` any response carried (our key's header
        # says 200 a minute), None until one did.
        self.throttled = 0
        self.ratelimit_min_remaining: int | None = None
        self._categories = load_categories()

    # ─────────────────────────────────────────────────────────── transport

    def _record_rate_limit_headers(self, headers) -> None:
        if not headers:
            return
        found = {k: v for k, v in dict(headers).items()
                if str(k).lower().startswith("x-ratelimit") or str(k).lower() == "retry-after"}
        if found:
            self._rate_limit_headers.append(found)
            for k, v in found.items():
                if str(k).lower() == "x-ratelimit-remaining":
                    try:
                        left = int(str(v).strip())
                    except ValueError:
                        continue
                    if self.ratelimit_min_remaining is None or left < self.ratelimit_min_remaining:
                        self.ratelimit_min_remaining = left

    def _request(self, method: str, path: str, body: dict | None = None,
                params: dict | None = None):
        """One HTTP call. `api_key` rides in the query string, never a
        header. Exponential backoff, up to `max_retries`, on 429 (honouring
        an integer `Retry-After`) and, for a GET only, on 5xx and network
        errors (timeouts, dropped connections); then raises. A write is
        never retried on a 5xx or a network error: it may have landed. Every other `HTTPError` raises `SmartleadError` with a
        REDACTED url. Returns the parsed JSON — a dict OR a bare list,
        since Smartlead returns bare lists from several endpoints. A 2xx
        non-JSON body goes through `_parse_body`: a write returns
        `{"ok": True, "raw": ...}`, a GET raises `SmartleadError`."""
        query = dict(params or {})
        query["api_key"] = self.api_key
        url = self.base_url + path + "?" + urllib.parse.urlencode(query)
        headers = {"User-Agent": USER_AGENT}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()

        attempt = 0
        throttled_here = 0      # this call's retried 429s; counted once it gets through
        while True:
            req = urllib.request.Request(url, method=method, data=data, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    self._record_rate_limit_headers(r.headers)
                    raw = r.read()
                    status = getattr(r, "status", None)
                    self.throttled += throttled_here
                    return self._parse_body(method, url, raw, status)
            except urllib.error.HTTPError as e:
                self._record_rate_limit_headers(getattr(e, "headers", None))
                # 5xx is retried on a GET only: a write that errored may
                # still have landed, and a second POST could push twice.
                retryable = e.code == 429 or (method == "GET" and e.code in RETRY_GET_STATUSES)
                if retryable and attempt < self.max_retries:
                    retry_after = _retry_after_seconds(e.headers)
                    wait = retry_after if retry_after is not None else 0.5 * (2 ** attempt)
                    self._sleep(wait)
                    attempt += 1
                    throttled_here += e.code == 429
                    continue
                raise SmartleadError(
                    f"smartlead {method} {redact(url)} -> {e.code}: "
                    f"{e.read()[:300].decode(errors='replace')}"
                ) from None
            except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
                # A timeout or dropped connection (2026-10-12: one slow
                # warm-up read killed three dispatches). GETs back off and
                # retry, then raise SmartleadError so callers' own handling
                # applies; a write re-raises unchanged, never retried.
                if method != "GET":
                    raise
                if attempt < self.max_retries:
                    self._sleep(0.5 * (2 ** attempt))
                    attempt += 1
                    continue
                raise SmartleadError(
                    f"smartlead {method} {redact(url)} -> network error after "
                    f"{attempt} retries: {type(e).__name__}"
                ) from None

    def _parse_body(self, method: str, url: str, raw: bytes, status=None):
        """A 2xx body -> what `_request` returns. Empty -> `{}`; JSON -> the
        parsed dict or bare list. A 2xx body that is NOT JSON (2026-10-27,
        DS4 step 8: `DELETE /campaigns/{cid}/leads/{id}` answered 200 with
        plain text, PROBE-0 saw the same on reply-email-thread):
        - a write (POST/PATCH/PUT/DELETE) LANDED, so it returns
          `{"ok": True, "raw": <text, at most 500 chars>}` instead of
          raising. Raising there left callers half-done (the lead was gone
          but unpush never set the enrollment to Never sent).
        - a GET has no usable answer, so it raises `SmartleadError` naming
          the redacted URL and the status. Never a bare JSONDecodeError.
        The key is scrubbed from the body text too, in case a vendor page
        ever echoes the request URL back."""
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except ValueError:      # JSONDecodeError, and UnicodeDecodeError on bytes
            pass
        text = raw.decode("utf-8", errors="replace")
        if self.api_key:
            text = text.replace(self.api_key, "***")
        text = redact(text)
        if method.upper() in WRITE_METHODS:
            return {"ok": True, "raw": text[:500]}
        raise SmartleadError(
            f"smartlead {method} {redact(url)} -> {status or '2xx'} "
            f"with a non-JSON body: {text[:200]!r}"
        )

    def _get_404_none(self, path: str, params: dict | None = None):
        try:
            return self._request("GET", path, params=params)
        except SmartleadError as e:
            if "-> 404" in str(e):
                return None
            raise

    def _warn(self, message: str) -> None:
        if callable(self.logger):
            self.logger(message)
        else:
            print(f"[smartlead] {message}", file=sys.stderr)

    # ─────────────────────────────────────────────────────────── campaigns

    def campaign(self, cid) -> Campaign | None:
        """Four reads fanned into one `Campaign`, cached per instance keyed
        by `str(cid)` so a run judging up to 35 campaigns issues one
        fetch-set per id, never four per call site."""
        key = str(cid)
        if key in self._campaign_cache:
            return self._campaign_cache[key]
        if not self.api_key:
            return None

        camp = self._get_404_none(f"/campaigns/{key}")
        if camp is None:
            self._campaign_cache[key] = None
            return None

        sequences = self._request("GET", f"/campaigns/{key}/sequences")
        if isinstance(sequences, dict):
            sequences = sequences.get("data") or []
        sequences = list(sequences or [])

        assigned = self._request("GET", f"/campaigns/{key}/email-accounts")
        if isinstance(assigned, dict):
            assigned = assigned.get("data") or assigned.get("email_accounts") or []
        assigned = list(assigned or [])

        fleet_by_id: dict[str, Account] | None = None
        for acct in assigned:
            if acct.get("bcc") is not None:
                continue
            if fleet_by_id is None:
                fleet_by_id = {str(a.raw.get("id")): a
                              for a in self.accounts(warmup_stats=False).values()}
            match = fleet_by_id.get(str(acct.get("id")))
            if match is not None:
                acct["bcc"] = list(match.bcc)

        result = assemble_campaign(camp, sequences, assigned)
        self._campaign_cache[key] = result
        return result

    def invalidate(self, cid: str | None = None) -> None:
        if cid is None:
            self._campaign_cache.clear()
        else:
            self._campaign_cache.pop(str(cid), None)

    def campaigns(self) -> list[Campaign]:
        """`GET /campaigns`, offset/limit paged. The LIST endpoint carries
        no sequences or accounts — inventing them would be a lie — so every
        row here has empty `steps`/`senders`; a caller needing those calls
        `campaign(id)`."""
        if not self.api_key:
            return []
        out: list[Campaign] = []
        limit = 100
        offset = 0
        seen: set[int] = set()
        while True:
            if offset in seen:
                break
            seen.add(offset)
            resp = self._request("GET", "/campaigns", params={"limit": limit, "offset": offset})
            rows = resp if isinstance(resp, list) else ((resp or {}).get("data") or [])
            out.extend(assemble_campaign(row, [], []) for row in rows)
            if not rows or len(rows) < limit:
                break
            offset += limit
        return out

    def lead_status_counts(self, cid) -> dict[str, int]:
        """`GET /campaigns/{id}/leads`, offset/limit paged the same way
        `campaigns()`/`accounts()` are: `{STATUS: n}` over every lead on
        this one campaign (CONTEXT.md §3.14 "inspect --legacy", "legacy
        lead status counts"). This is a read, never gated on `dry_run`
        (the same rule `campaign()` follows), so `inspect` can always
        print it; only a missing `api_key` short-circuits to `{}`, the
        same empty-dict-on-no-key shape every other list method here
        returns. Mirrors the hand count the 2026-10-25 pause run recorded
        (`tools/ingest/runs/2026-10-25-pause-old-sales.json`'s
        `status_before`: `INPROGRESS`/`COMPLETED`/`BLOCKED`/`PAUSED`),
        upper-cased, defensive about which shape a lead row's own status
        lives on (`_lead_status_for_campaign`)."""
        if not self.api_key:
            return {}
        counts: dict[str, int] = {}
        limit = 100
        offset = 0
        seen: set[int] = set()
        while True:
            if offset in seen:
                break
            seen.add(offset)
            resp = self._request("GET", f"/campaigns/{cid}/leads",
                                 params={"limit": limit, "offset": offset})
            rows = resp if isinstance(resp, list) else ((resp or {}).get("data") or [])
            for row in rows:
                status = _lead_status_for_campaign(row, cid)
                if status:
                    counts[status] = counts.get(status, 0) + 1
            if not rows or len(rows) < limit:
                break
            offset += limit
        return counts

    def create_campaign(self, name: str, config: dict) -> Campaign:
        """The five-call sequence, each step read back and compared to what
        was sent. Missing config keys are simply skipped (a name-only
        create is legal). Raises `SmartleadCreateIncomplete` when anything
        did not verify — never a bare failure."""
        if self.dry_run or not self.api_key:
            return Campaign(id="", name=name, raw={"dry_run": True, "config": config})

        created = self._request("POST", "/campaigns/create", {"name": name})
        cid = str((created or {}).get("id") or (created or {}).get("campaign_id") or "")
        if not cid:
            raise SmartleadError("smartlead campaign create returned no id")

        problems: list[str] = []
        try:
            steps = config.get("steps")
            if steps:
                before = to_smartlead_delays([s.delay_after_days for s in steps])
                payload = _build_sequences_payload(steps, before)
                self._request("POST", f"/campaigns/{cid}/sequences", {"sequences": payload})
                readback = self._request("GET", f"/campaigns/{cid}/sequences") or []
                if isinstance(readback, dict):
                    readback = readback.get("data") or []
                ordered = sorted(readback, key=lambda s: int(s.get("seq_number") or 0))
                actual_before = [int((s.get("seq_delay_details") or {}).get("delay_in_days") or 0)
                                for s in ordered]
                if actual_before != before:
                    problems.append(f"sequence delays did not round-trip: sent {before}, "
                                    f"read back {actual_before}")
                for i, step in enumerate(steps):
                    if i >= len(ordered):
                        problems.append(f"step {i + 1} missing from read-back")
                        continue
                    row = ordered[i]
                    row_variants = row.get("sequence_variants") or []
                    for j, variant in enumerate(step.variants):
                        if j < len(row_variants):
                            rv = row_variants[j]
                            if (rv.get("subject") or "") != variant.subject or \
                                    (rv.get("email_body") or "") != variant.body:
                                problems.append(f"step {i + 1} variant {j + 1} did not match on read-back")
                        elif j == 0:
                            if (row.get("subject") or "") != variant.subject or \
                                    (row.get("email_body") or "") != variant.body:
                                problems.append(f"step {i + 1} top-level subject/body did not match on read-back")
                        else:
                            problems.append(f"step {i + 1} variant {j + 1} missing from read-back")

            settings_cfg = config.get("settings")
            if settings_cfg:
                self._request("POST", f"/campaigns/{cid}/settings", settings_cfg)
                after_camp = self._request("GET", f"/campaigns/{cid}") or {}
                for field, desired in settings_cfg.items():
                    if not _write_verified(desired, after_camp.get(field)):
                        problems.append(f"settings.{field} did not take (wanted {desired!r}, "
                                        f"got {after_camp.get(field)!r})")

            schedule_cfg = config.get("schedule")
            if schedule_cfg:
                self._post_full_schedule(cid, schedule_cfg)
                # NOT `after_camp.get(field)` — `field` is a WRITE-side name
                # (`timezone`, `days_of_the_week`, ...) and the raw GET body
                # never carries those at top level (`assemble_campaign`'s
                # note: they're nested under `scheduler_cron_value` plus
                # differently-spelled top-level `min_time_btwn_emails`/
                # `max_leads_per_day`). Comparing the write name against the
                # raw read body made every schedule write report as
                # "did not take" even when it landed — `_current_schedule_
                # for_write` is the one place this translation happens; use
                # its output here too, exactly like `_post_full_schedule`
                # itself does to build the merge base.
                after_camp = self._request("GET", f"/campaigns/{cid}") or {}
                after_schedule = _current_schedule_for_write(after_camp)
                for field, desired in schedule_cfg.items():
                    if not _write_verified(desired, after_schedule.get(field)):
                        problems.append(f"schedule.{field} did not take (wanted {desired!r}, "
                                        f"got {after_schedule.get(field)!r})")

            senders_cfg = config.get("senders")
            if senders_cfg:
                fleet = self.accounts(warmup_stats=False)
                ids, unresolved = [], []
                for email in senders_cfg:
                    acct = fleet.get(str(email).strip().lower())
                    if acct is None:
                        unresolved.append(email)
                    else:
                        ids.append(acct.raw.get("id"))
                if unresolved:
                    problems.append(f"senders not resolved to an account id: {', '.join(map(str, unresolved))}")
                if ids:
                    self._request("POST", f"/campaigns/{cid}/email-accounts", {"email_account_ids": ids})
                    readback = self._request("GET", f"/campaigns/{cid}/email-accounts") or []
                    if isinstance(readback, dict):
                        readback = readback.get("data") or []
                    got_ids = {str(a.get("id")) for a in readback}
                    missing = [str(i) for i in ids if str(i) not in got_ids]
                    if missing:
                        problems.append(f"senders not present on read-back: {', '.join(missing)}")
        finally:
            self.invalidate(cid)

        if problems:
            raise SmartleadCreateIncomplete(cid, problems)
        return self.campaign(cid)

    def rename_campaign(self, cid, name: str) -> dict:
        """§7 Q1 is UNKNOWN: implemented against the best-documented path.
        Never reports success on the strength of a 2xx alone — the
        read-back name has to have actually changed."""
        if self.dry_run or not self.api_key:
            return {"dry_run": True, "id": cid, "patch": {"name": name}}
        self._request("POST", f"/campaigns/{cid}/settings", {"name": name})
        after = self._request("GET", f"/campaigns/{cid}") or {}
        self.invalidate(cid)
        if after.get("name") != name:
            raise SmartleadRenameUnsupported(
                "smartlead rename did not take (design §7 Q1: no documented "
                "rename endpoint found) — campaign_reconcile's create+orphan "
                "fallback is the documented path around this"
            )
        return {"id": str(cid), "name": name}

    def _post_full_schedule(self, cid, fields: dict) -> None:
        """`POST /campaigns/{id}/schedule` takes the WHOLE schedule object,
        not a field patch — confirmed live 2026-09-15, a single-field POST
        (e.g. just `start_hour`) 400s with `"timezone" is required"`.
        Reads the campaign's own current schedule fields (translated from
        the read shape via `_current_schedule_for_write`) and layers the
        desired ones on top before posting, so a partial patch from
        `update_campaign` (or a partial `schedule` block passed into
        `create_campaign`) round-trips instead of 400ing.

        A campaign with NO schedule configured yet (a fresh create with no
        `schedule` in its config) has nothing to merge `timezone` in from —
        Smartlead requires it on every write and there is no safe default
        to guess here, so a patch that still lacks it after the merge
        raises `ValueError` naming exactly what's missing, rather than
        letting Smartlead's opaque 400 surface. The first schedule write
        for any campaign must be a complete one (WP13's job when it first
        connects a campaign to the fleet); only edits after that may be
        partial.

        LIVE-CONFIRMED 2026-09-15 23:xx (the WP12 apply,
        `tools/ingest/runs/2026-09-15-campaign-reconcile-wp12-apply-variants-apply.json`):
        `days_of_the_week` is required on exactly the same terms as
        `timezone` — a fresh campaign's schedule write 400'd with
        `"\"days_of_the_week\" is required"` even though `timezone`,
        `start_hour`, `end_hour`, `min_time_btw_emails` and
        `max_new_leads_per_day` were all present. That is what actually
        stopped all 35 campaigns created that run at `apply:api_error`
        before an id was ever written back. Both required fields are
        checked here now, together, so a caller finds out everything
        that's missing in one raise rather than one 400 at a time.
        `SMARTLEAD_WEEKDAYS_MON_FRI` is the numbering the official
        reference documents (0=Sunday..6=Saturday) for a caller building
        this repo's standard Monday-Friday window."""
        current = self.campaign(cid)
        current_raw = (current.raw if current else {}) or {}
        full = _current_schedule_for_write(current_raw)
        full.update(fields)
        missing = [k for k in ("timezone", "days_of_the_week") if full.get(k) is None]
        if missing:
            raise ValueError(
                f"_post_full_schedule: campaign {cid} has no existing schedule for "
                f"{' and '.join(missing)} and this patch ({sorted(fields)}) does "
                f"not supply {'it' if len(missing) == 1 else 'them'} — Smartlead's "
                f"schedule endpoint requires both 'timezone' and "
                f"'days_of_the_week' whenever there is nothing to inherit them "
                f"from; the first schedule write for a campaign must be complete"
            )
        self._request("POST", f"/campaigns/{cid}/schedule", full)

    def update_campaign(self, cid, patch: dict) -> dict:
        # FIRST LINE, non-negotiable, mirroring InstantlyProvider.update_campaign:
        if "status" in patch:
            raise ValueError("update_campaign refuses a 'status' key: campaigns "
                             "are never activated or paused from here")
        endpoints = route_patch(patch)
        if self.dry_run or not self.api_key:
            return {"dry_run": True, "id": cid, "patch": patch, "endpoints": endpoints}

        applied: dict[str, dict] = {}
        unverified: list[str] = []
        for bucket in ("settings", "schedule", "email-accounts"):
            fields = endpoints[bucket]
            if not fields:
                continue
            if bucket == "schedule":
                self._post_full_schedule(cid, fields)
            else:
                self._request("POST", f"/campaigns/{cid}/{bucket}", fields)
            applied[bucket] = fields
            if bucket == "email-accounts":
                assigned = self._request("GET", f"/campaigns/{cid}/email-accounts") or []
                if isinstance(assigned, dict):
                    assigned = assigned.get("data") or []
                got_ids = {str(a.get("id")) for a in assigned}
                for field, desired in fields.items():
                    wanted = {str(v) for v in desired} if isinstance(desired, list) else set()
                    if wanted and not wanted.issubset(got_ids):
                        unverified.append(field)
            elif bucket == "schedule":
                # Same translation `create_campaign`'s schedule verification
                # needs, for the identical reason — `field` here is a
                # WRITE-side name and the raw GET body never carries it at
                # top level.
                after = self._request("GET", f"/campaigns/{cid}") or {}
                after_schedule = _current_schedule_for_write(after)
                for field, desired in fields.items():
                    if not _write_verified(desired, after_schedule.get(field)):
                        unverified.append(field)
            else:
                after = self._request("GET", f"/campaigns/{cid}") or {}
                for field, desired in fields.items():
                    if not _write_verified(desired, after.get(field)):
                        unverified.append(field)
        self.invalidate(cid)
        return {"id": str(cid), "applied": applied, "unverified": unverified}

    def _set_status(self, cid, status: str) -> None:
        if status == "STOPPED":
            raise ValueError("smartlead status 'STOPPED' is permanent and "
                             "must never be written by this codebase")
        self._request("POST", f"/campaigns/{cid}/status", {"status": status})

    def activate(self, cid, apply_change: Callable[[], None] | None = None) -> None:
        """The ONLY status write in this module. Smartlead's own documented
        constraint (sequences cannot be edited while ACTIVE) is absorbed
        here: pause -> apply_change -> resume, counting `reactivations`
        exactly as `InstantlyProvider._patch_and_recover` does today.

        Unlike that precedent — which recovers from a pause INSTANTLY
        itself causes — this method deliberately causes the pause, so it
        owns restoring it. The resume always runs, even when
        `apply_change` raises (a `SmartleadError`, an exhausted retry, a
        timeout): a campaign this method paused must never be left paused
        indefinitely with no reactivation attempt. When the edit failed,
        its exception is re-raised AFTER the resume, so the caller still
        learns the edit did not take."""
        if self.dry_run or not self.api_key:
            return
        campaign = self.campaign(cid)
        status = campaign.status if campaign else "unknown"
        try:
            if status == "active":
                if apply_change is None:
                    return
                self._set_status(cid, "PAUSED")
                edit_exc: Exception | None = None
                try:
                    apply_change()
                except Exception as e:
                    edit_exc = e
                self._set_status(cid, "START")
                self.reactivations += 1
                if edit_exc is None:
                    self._warn(f"smartlead campaign {cid} was paused to edit while "
                              f"active; re-activated")
                else:
                    self._warn(f"smartlead campaign {cid} was paused to edit while "
                              f"active; the edit raised ({edit_exc}) but it was "
                              f"still re-activated rather than left paused")
                    raise edit_exc
            else:
                if apply_change is not None:
                    apply_change()
                self._set_status(cid, "START")
        finally:
            self.invalidate(cid)

    # ─────────────────────────────────────────────────────────── sequences

    def set_sequence(self, cid, steps: list[Step], *, ids: list[tuple] | None = None) -> None:
        """`ids` (`sequence_ids(live.raw["sequences"])`) edits in place;
        see `_build_sequences_payload`. Smartlead refuses a sequence edit
        while the campaign is ACTIVE, so a live campaign's edit goes
        through `activate(cid, apply_change=...)`."""
        if self.dry_run or not self.api_key:
            return
        before = to_smartlead_delays([s.delay_after_days for s in steps])
        payload = _build_sequences_payload(steps, before, ids=ids)
        self._request("POST", f"/campaigns/{cid}/sequences", {"sequences": payload})
        self.invalidate(cid)

    # ─────────────────────────────────────────────────────────── accounts

    def accounts(self, *, warmup_stats: bool = True) -> dict[str, Account]:
        """`GET /email-accounts/`, offset/limit paged, plus per-account
        `GET /email-accounts/{id}/warmup-stats` when `warmup_stats`. Cached
        per instance keyed by `warmup_stats` itself (a `False` fetch and a
        `True` fetch are never the same map): one fleet read per flag value
        serves a 35-campaign run. A per-account warmup-stats failure never
        aborts the fleet read — it is stored as `{"error": str(e)}`
        instead."""
        cached = self._accounts_cache.get(warmup_stats)
        if cached is not None:
            return cached
        if not self.api_key:
            return {}

        out: dict[str, Account] = {}
        limit = 100
        offset = 0
        seen: set[int] = set()
        while True:
            if offset in seen:
                break
            seen.add(offset)
            resp = self._request("GET", "/email-accounts/", params={"limit": limit, "offset": offset})
            rows = resp if isinstance(resp, list) else ((resp or {}).get("data") or [])
            for raw in rows:
                warmup = None
                if warmup_stats:
                    try:
                        warmup = self._request("GET", f"/email-accounts/{raw.get('id')}/warmup-stats")
                    except SmartleadError as e:
                        warmup = {"error": str(e)}
                account = to_account(raw, enrich_warmup(raw, warmup))
                if account.email:
                    out[account.email] = account
            if not rows or len(rows) < limit:
                break
            offset += limit

        self._accounts_cache[warmup_stats] = out
        return out

    def assign_accounts(self, cid, emails: list[str]) -> None:
        fleet = self.accounts(warmup_stats=False)
        ids, unresolved = [], []
        for email in emails:
            acct = fleet.get(str(email).strip().lower())
            if acct is None:
                unresolved.append(email)
            else:
                ids.append(acct.raw.get("id"))
        if unresolved:
            raise ValueError(f"assign_accounts: unresolved email(s): {', '.join(unresolved)}")
        if self.dry_run or not self.api_key:
            return
        self._request("POST", f"/campaigns/{cid}/email-accounts", {"email_account_ids": ids})
        readback = self._request("GET", f"/campaigns/{cid}/email-accounts") or []
        if isinstance(readback, dict):
            readback = readback.get("data") or []
        got = {str(a.get("id")) for a in readback}
        missing = [str(i) for i in ids if str(i) not in got]
        if missing:
            raise SmartleadError(f"assign_accounts: id(s) not present on read-back: {', '.join(missing)}")
        self.invalidate(cid)

    # ─────────────────────────────────────────────────────────────── leads

    def add_lead(self, cid, lead: dict) -> bool:
        if self.dry_run or not self.api_key:
            self.pushes_skipped += 1
            return True
        resp = self._request("POST", f"/campaigns/{cid}/leads", body=lead_body(lead))
        return _add_lead_ok(resp)

    def campaigns_holding(self, emails: list[str]) -> dict[str, set[str]]:
        """ONE `GET /leads/?email=` per unique lowercased address — no
        100-per-request batch exists on Smartlead. Omits addresses with no
        membership, mirroring `leads_by_email`'s defaultdict->dict."""
        if not self.api_key:
            return {}
        out: dict[str, set[str]] = {}
        unique = list(dict.fromkeys(e.strip().lower() for e in emails if e and e.strip()))
        for email in unique:
            resp = self._request("GET", "/leads/", params={"email": email})
            ids = _campaign_ids_from_lead(resp)
            if ids:
                out[email] = ids
        return out

    def _resolve_lead_id(self, email: str) -> str | None:
        resp = self._request("GET", "/leads/", params={"email": email})
        return _lead_id_from_response(resp)

    def pause_lead(self, cid, email: str) -> bool:
        if self.dry_run or not self.api_key:
            return True
        lead_id = self._resolve_lead_id(email)
        if lead_id is None:
            return False
        self._request("POST", f"/campaigns/{cid}/leads/{lead_id}/pause")
        return True

    def delete_lead(self, cid, email: str) -> bool:
        """DS-8 (`sales_campaigns unpush`): remove a lead from a campaign
        outright. The no-`--fix` branch (the enrollment is then set
        `Never sent` with an ended_date by the caller) and the first half
        of the `--fix` repair (delete, then `add_lead` the corrected
        payload. Smartlead v1 has no documented in-place edit of a
        lead's custom fields, so a repair is a clean delete + re-add,
        never a partial PATCH that could leave stale and fresh fields
        mixed). Same dry/no-key/not-found shape as `pause_lead`/
        `resume_lead`."""
        if self.dry_run or not self.api_key:
            return True
        lead_id = self._resolve_lead_id(email)
        if lead_id is None:
            return False
        self._request("DELETE", f"/campaigns/{cid}/leads/{lead_id}")
        return True

    def resume_lead(self, cid, email: str) -> bool:
        """DS-4: the pair to `pause_lead`. `unpush --fix --resume` (W5's
        `sales_campaigns.py`) calls this after a lead a bad read-back
        paused (`push:readback_paused`) has had its 4 custom fields
        rewritten and re-verified, to put it back in the sequence. Same
        shape as `pause_lead` byte for byte: dry/no-key short-circuits
        True, a lead Smartlead can't find is False, never raises."""
        if self.dry_run or not self.api_key:
            return True
        lead_id = self._resolve_lead_id(email)
        if lead_id is None:
            return False
        self._request("POST", f"/campaigns/{cid}/leads/{lead_id}/resume")
        return True

    def unsubscribe_lead(self, email: str) -> bool:
        """Smartlead documents this as IRREVERSIBLE (global: every campaign).
        --smoke never calls it. It may only ever be invoked from the exact
        paths named for it: the design's (context/process/10-smartlead-
        migration.md §1.7, #49) and the one sanctioned caller today, fast
        reply's systematic opt-out (Luka 2026-10-09, decisions.md):
        `reply_agent.Agent._smartlead_unsubscribe`, reached only when a
        reply asks us to stop AND both the keyword check and the model
        agree, or when Luka presses Unsubscribe on the "Unsubscribe?" card."""
        if self.dry_run or not self.api_key:
            return True
        lead_id = self._resolve_lead_id(email)
        if lead_id is None:
            return False
        # IRREVERSIBLE — see the docstring above. Never call this speculatively.
        self._request("POST", f"/leads/{lead_id}/unsubscribe")
        return True

    # ────────────────────────────────────────────────────────── analytics

    def _fetch_analytics(self, cid) -> dict | None:
        paths = (self._analytics_path,) if self._analytics_path else ANALYTICS_PATHS
        for template in paths:
            try:
                resp = self._request("GET", template.format(id=cid))
            except SmartleadError:
                continue
            self._analytics_path = template
            return resp if isinstance(resp, dict) else {}
        return None

    def analytics(self) -> list[dict]:
        if not self.api_key:
            return []
        rows = []
        for campaign in self.campaigns():
            raw = self._fetch_analytics(campaign.id)
            if raw is None:
                continue
            rows.append(analytics_row(campaign, raw))
        return rows

    def lead_cap(self, incoming: int) -> dict | None:
        """Same dict shape `preflight.fetch_lead_cap`'s analytics fallback
        already returns (`held`/`incoming`/`limit`/`free`/`would_be`/`over`)
        — `judge_batch` reads `gates.lead_cap.get("over")` and the refusal
        message reads `cap['held']`/`cap['free']`, and `fetch_lead_cap`
        passes this dict straight through verbatim plus a `source` key, so
        this is the one place that shape has to be right (review fix,
        2026-09-16: this used to return `{limit, used, incoming,
        would_exceed}`, a different-looking dict the gate silently never
        matched — `over` was always absent, so the 30,000-contact cap never
        fired)."""
        if not self.api_key:
            return None
        limit = SMARTLEAD_LEAD_CAP
        env_val = os.environ.get("SMARTLEAD_LEAD_CAP")
        if env_val:
            try:
                parsed = int(env_val)
            except ValueError:
                parsed = None
            if parsed is not None:
                if parsed <= 0:
                    # Unlimited Smart, design §1.4 row 29 — no ceiling.
                    return None
                limit = parsed
        held = sum(row.get("leads_count") or 0 for row in self.analytics())
        would_be = held + incoming
        return {"held": held, "incoming": incoming, "limit": limit,
               "free": max(limit - held, 0), "would_be": would_be,
               "over": would_be > limit}

    # ─────────────────────────────────────────────────────────── webhooks

    def verify_webhook(self, headers: dict, raw_body: bytes) -> bool:
        """A missing secret or a missing signature header is a FAILURE,
        never a silent bypass."""
        secret = os.environ.get("SMARTLEAD_WEBHOOK_SECRET")
        if not secret:
            return False
        lowered = {str(k).lower(): v for k, v in (headers or {}).items()}
        signature = lowered.get("x-smartlead-signature")
        if not signature:
            return False
        signature = signature.strip()
        if signature.lower().startswith("sha256="):
            signature = signature[len("sha256="):]
        return hmac.compare_digest(signature, webhook_digest(secret, raw_body))

    def normalise_event(self, payload: dict, headers: dict | None = None) -> Event | None:
        return to_event(payload, headers, self._categories)

    # ═══════════════════════ fleet-only extension methods (WP13, fleet.py) ═══
    # NOT on the shared SendingProvider Protocol — Instantly has no
    # equivalent (instantly_setup.py only ever configures mailboxes Jay
    # already connected by hand). These exist so tools/ingest/fleet.py can
    # call them directly on the concrete SmartleadProvider.

    def save_oauth_account(self, kind: Literal["OUTLOOK", "GMAIL"], credentials: dict) -> Account:
        if kind not in ("OUTLOOK", "GMAIL"):
            raise ValueError(f"save_oauth_account: kind must be OUTLOOK or GMAIL, got {kind!r}")
        if self.dry_run or not self.api_key:
            return Account(email=(credentials.get("email") or "").lower(), raw={"dry_run": True})
        # NEVER log or echo a token: `body` goes straight to `_request`,
        # which never logs a payload, only a redacted URL on error.
        body = {"type": kind, **credentials}
        resp = self._request("POST", "/email-accounts/save-oauth", body)
        self._accounts_cache.clear()
        return to_account(resp or {})

    def save_smtp_account(self, credentials: dict) -> Account:
        if not (credentials.get("from_email") or credentials.get("email")):
            raise ValueError("save_smtp_account: credentials must include from_email or email")
        if self.dry_run or not self.api_key:
            email = (credentials.get("from_email") or credentials.get("email") or "").lower()
            return Account(email=email, raw={"dry_run": True})
        # NEVER log a password — same posture as save_oauth_account's token.
        resp = self._request("POST", "/email-accounts/save", dict(credentials))
        self._accounts_cache.clear()
        return to_account(resp or {})

    def set_warmup(self, email: str, config: dict) -> None:
        extra = set(config) - _ALLOWED_WARMUP_FIELDS
        if extra:
            raise ValueError(f"set_warmup: unrecognised field(s): {', '.join(sorted(extra))}")
        if self.dry_run or not self.api_key:
            return
        acct = self.accounts(warmup_stats=False).get(email.strip().lower())
        if acct is None:
            raise ValueError(f"set_warmup: no such mailbox {email!r}")
        self._request("POST", f"/email-accounts/{acct.raw.get('id')}/warmup", dict(config))

    def warmup_stats(self, email: str) -> dict:
        if not self.api_key:
            return {}
        acct = self.accounts(warmup_stats=False).get(email.strip().lower())
        if acct is None:
            raise ValueError(f"warmup_stats: no such mailbox {email!r}")
        return self._request("GET", f"/email-accounts/{acct.raw.get('id')}/warmup-stats")

    def set_account_bcc(self, email: str, bcc: list[str]) -> None:
        """The write side of the REQUIRED_BCC invariant (design §1.3 row
        14). **Fixed 2026-09-18 (live pilot failure) — this used to POST
        `{"id", "bcc"}` to `/email-accounts/save`, the CREATE route, on the
        theory that a partial body there updates in place. It doesn't:
        that route requires a FULL body even when `id` is present — proven
        live, 8/8 already-connected Google mailboxes 400'd `"from_name" is
        required"` (`tools/ingest/runs/2026-09-17-pilot-connect-apply-2.json`),
        matching `api.smartlead.ai/api-reference/email-accounts/add-smtp`'s
        own documented 400 example verbatim.

        Smartlead documents a SEPARATE, dedicated update route for exactly
        this: `POST /email-accounts/{id}` (no `/save` suffix) — "Update
        Email Account" (api.smartlead.ai/api-reference/email-accounts/update,
        fetched 2026-09-18). Every field is optional and omitted fields are
        left unchanged (`max_email_per_day`, `from_name`,
        `custom_tracking_url`, `bcc`, `signature`, `client_id`,
        `time_to_wait_in_mins`, a suspend flag) — no SMTP/IMAP credentials,
        no password, ever required. Corroborated by two independent
        sources: helpcenter.smartlead.ai/en/articles/125's own endpoint
        list (`POST /email-accounts/{email_account_id}` — "Update email
        account") and the api-evangelist OpenAPI mirror's
        `POST /v1/email-accounts/{account_id}` "Update Email Account"
        operation. This now calls that route with only the field being
        changed — never the create route, never a resent credential."""
        if self.dry_run or not self.api_key:
            return
        acct = self.accounts(warmup_stats=False).get(email.strip().lower())
        if acct is None:
            raise ValueError(f"set_account_bcc: no such mailbox {email!r}")
        self._request("POST", f"/email-accounts/{acct.raw.get('id')}",
                      {"bcc": ",".join(bcc)})
        self._accounts_cache.clear()
        updated = self.accounts(warmup_stats=False).get(email.strip().lower())
        wanted = {b.strip() for b in bcc if b.strip()}
        if updated is None or set(updated.bcc) != wanted:
            raise SmartleadError(f"set_account_bcc: value did not land for {email!r}")

    def set_daily_limit(self, email: str, limit: int) -> None:
        """`fleet limits`'s write — the SAME dedicated update route
        `set_account_bcc` above uses (`POST /email-accounts/{id}`), for the
        daily send cap instead of the BCC field. Sent as `max_email_per_day`
        (the only spelling the route accepts); `to_account`'s own read
        (`daily_limit`) checks `max_email_per_day` FIRST and
        `message_per_day` second (its docstring's precedent: a Smartlead
        write-side and read-side field name are not always the same
        spelling — see `to_account`'s `bcc`/`bcc_email` split above), so
        the read-back below accepts EITHER key landing the value rather
        than assuming which one a live GET actually echoes back."""
        if self.dry_run or not self.api_key:
            return
        acct = self.accounts(warmup_stats=False).get(email.strip().lower())
        if acct is None:
            raise ValueError(f"set_daily_limit: no such mailbox {email!r}")
        # Live 2026-09-18: the update route REJECTS `message_per_day`
        # (400 '"message_per_day" is not allowed') and accepts
        # `max_email_per_day`, which the account list then echoes back as
        # `message_per_day`. Write-side and read-side spellings differ.
        self._request("POST", f"/email-accounts/{acct.raw.get('id')}",
                      {"max_email_per_day": limit})
        self._accounts_cache.clear()
        updated = self.accounts(warmup_stats=False).get(email.strip().lower())
        landed = updated is not None and (
            updated.daily_limit == limit or updated.raw.get("message_per_day") == limit)
        if not landed:
            raise SmartleadError(f"set_daily_limit: value did not land for {email!r}")


# ══════════════════════════════════════════════════════════════════ --smoke CLI
#
# Resolves every one of the 14 design §7 questions against the LIVE
# Smartlead API, PLUS exactly one throwaway write: create zz-smoke-<date>,
# set a 3-step sequence, prove the delay round trip, probe a handful of
# unknowns against it, then delete it — in a try/finally, so a mid-run
# failure still attempts the delete. THERE IS NO --apply FLAG in this
# module; this is the only write path that exists.

def _run_smoke(label: str | None) -> int:
    from .reasons import SMOKE_FLAGS, SMOKE_REASONS, SMOKE_STAGES  # sibling unit's addition

    api_key = os.environ.get("SMARTLEAD_API_KEY")
    if not api_key:
        print("SMARTLEAD_API_KEY is not set. --smoke needs a live key to "
              "resolve the design section 7 questions. Set it in .env and re-run.",
              file=sys.stderr)
        return 2

    provider = SmartleadProvider(api_key=api_key, dry_run=False)
    ledger = Ledger("smartlead-smoke", vocabulary=SMOKE_REASONS, flag_vocabulary=SMOKE_FLAGS)
    stages = {stage_name: ledger.stage(stage_name) for stage_name in SMOKE_STAGES}
    questions = stages["questions"]
    writes = stages["writes"]

    qids = [f"q{i}" for i in range(1, 15)]
    questions.arrive(qids)
    smoke_name = f"zz-smoke-{date.today().isoformat()}"
    writes.arrive([smoke_name])

    answers: dict[str, str] = {}
    started = now_iso()

    def record(qid, text, *, unresolved=False, flag=None):
        answers[qid] = text
        if unresolved:
            questions.stop(qid, "smoke:unresolved", detail=text)
        else:
            questions.pass_on(qid)
        if flag:
            questions.flag(qid, flag, detail=text)

    def record_error(qid, exc):
        text = f"UNKNOWN (api_error: {exc})"
        answers[qid] = text
        questions.stop(qid, "smoke:api_error", detail=str(exc))

    def not_attempted(qid, why):
        text = f"NOT ATTEMPTED ({why})"
        answers[qid] = text
        questions.stop(qid, "smoke:not_attempted", detail=why)

    # ── read-only probes that need no write ──────────────────────────
    try:
        camps = provider.campaigns()
        overlap_found = False
        checked_any = False
        seen_counts: dict[str, int] = {}
        for c in camps[:20]:
            try:
                raw_accts = provider._request("GET", f"/campaigns/{c.id}/email-accounts") or []
            except SmartleadError:
                continue
            if isinstance(raw_accts, dict):
                raw_accts = raw_accts.get("data") or []
            checked_any = True
            for a in raw_accts:
                aid = str(a.get("id"))
                seen_counts[aid] = seen_counts.get(aid, 0) + 1
                if seen_counts[aid] > 1:
                    overlap_found = True
        # overlap_found=True is real positive evidence (an account really is
        # shared). overlap_found=False proves nothing — this workspace's
        # {len(camps)} campaigns just happen not to share one — so it never
        # counts as resolving the question on its own, only a live sighting
        # of overlap does.
        if not checked_any:
            record("q13", "UNKNOWN — no existing campaign with assigned accounts to check "
                         "(documented yes, with a shared-daily-limit caveat)", unresolved=True)
        elif overlap_found:
            record("q13", f"documented yes; LIVE CONFIRMED — observed a shared account "
                         f"across campaigns in this workspace's {len(camps)} campaigns")
        else:
            record("q13", f"documented yes, but NOT independently confirmed this run — "
                         f"no shared account observed across this workspace's {len(camps)} "
                         f"campaigns, which does not establish either way whether Smartlead "
                         f"would allow or refuse it", unresolved=True)
    except Exception as e:
        record_error("q13", e)

    try:
        provider.accounts(warmup_stats=False)
        plan_info = "UNKNOWN — no dedicated plan/limits endpoint answered"
        found = False
        for path in ("/client/", "/user/", "/plan/"):
            try:
                resp = provider._request("GET", path)
                # An endpoint answering with no exception is not the same as
                # answering WITH something — an empty body says nothing about
                # plan gating, so it must not count as resolving this.
                if resp not in (None, [], {}, ""):
                    plan_info = f"{path} -> {str(resp)[:200]}"
                    found = True
                    break
                plan_info = f"{path} -> {resp!r} (responded, but empty — no plan/limits content)"
            except SmartleadError:
                continue
        record("q14", f"the key works (reads succeed); {plan_info}", unresolved=not found)
    except Exception as e:
        record_error("q14", e)

    try:
        found_routes = []
        secret_seen = False
        for path in ("/webhooks/", "/webhook/", "/campaigns/webhooks"):
            try:
                resp = provider._request("GET", path)
                found_routes.append(path)
                if "secret" in json.dumps(resp).lower():
                    secret_seen = True
            except SmartleadError:
                continue
        if found_routes:
            record("q7", f"route(s) answering: {found_routes}")
        else:
            record("q7", "UNKNOWN — no webhook list route answered read-only", unresolved=True)
        if secret_seen:
            record("q8", "a webhook list response carries a field named 'secret'")
        else:
            record("q8", "UNKNOWN — no signing secret visible on any read-only route",
                  unresolved=True)
    except Exception as e:
        record_error("q7", e)
        not_attempted("q8", "q7 probe raised before a webhook route could be read")

    # Doc-only — cannot be settled by any API call.
    record("q9", "UNKNOWN — retry schedule cannot be observed without a real webhook "
                "delivery outage; the docs disagree (1/5/30 min x3 vs 1/5/15/60/360 min x5)",
          unresolved=True, flag="smoke:doc_only")
    record("q11", "UNKNOWN — no published bounce payload sample exists and none was "
                 "observed this run; never guess a field mapping for it",
          unresolved=True, flag="smoke:doc_only")

    # ── the one throwaway write ───────────────────────────────────────
    created_id: str | None = None
    round_trip_ok: bool | None = None
    delete_ok = False

    def assert_throwaway(cid) -> None:
        if created_id is None or str(cid) != str(created_id):
            raise SmartleadError("smoke guard: refusing to touch a campaign this run did not create")

    try:
        created = provider.create_campaign(smoke_name, {})
        if not created.id:
            raise SmartleadError("smartlead did not return an id for the smoke campaign")
        created_id = created.id
    except Exception as e:
        for qid in ("q1", "q2", "q3", "q4", "q5", "q6", "q12"):
            not_attempted(qid, f"campaign create failed: {e}")
        writes.stop(smoke_name, "smoke:create_failed", detail=str(e))
        ended = now_iso()
        return _finish(provider, ledger, questions, answers, label, started, ended,
                      round_trip_ok=False, delete_ok=False)

    try:
        # Q1: rename.
        try:
            assert_throwaway(created_id)
            provider.rename_campaign(created_id, smoke_name + "-renamed")
            record("q1", "a rename endpoint exists (POST .../settings {name}) and "
                        "the read-back name changed")
        except SmartleadRenameUnsupported as e:
            record("q1", f"no rename endpoint: {e}")
        except Exception as e:
            record_error("q1", e)

        # Design risk #1 — the delay round trip. A HARD failure, not tied
        # to any one numbered question; forces exit 1 at the end.
        try:
            assert_throwaway(created_id)
            provider.set_sequence(created_id, [
                Step(delay_after_days=3, variants=(Variant(subject="s1", body="b1"),)),
                Step(delay_after_days=5, variants=(Variant(subject="s2", body="b2"),)),
                Step(delay_after_days=0, variants=(Variant(subject="s3", body="b3"),)),
            ])
            readback = provider.campaign(created_id)
            got = tuple(s.delay_after_days for s in (readback.steps if readback else ()))
            round_trip_ok = got == (3, 5, 0)
            if not round_trip_ok:
                provider._warn(
                    f"SMOKE HARD FAILURE: delay round trip mismatch — sent (3, 5, 0), "
                    f"read back {got}. This is design risk #1, the exact bug class that "
                    f"double-sent two live campaigns."
                )
        except Exception as e:
            round_trip_ok = False
            provider._warn(f"SMOKE HARD FAILURE: delay round trip probe raised: {e}")

        # Q3: more than 20 custom_fields keys. `add_lead`'s own ok/upload_count
        # cannot detect truncation (Smartlead reports upload_count:1 whether
        # it kept 25 keys or silently dropped some) — only a read-back of the
        # lead, counting `custom_fields`, actually answers this.
        try:
            assert_throwaway(created_id)
            big_fields = {f"field_{i}": f"v{i}" for i in range(25)}
            q3_email = f"smoke-{date.today().isoformat()}@example.com"
            ok = provider.add_lead(created_id, {
                "email": q3_email,
                "first_name": "Smoke",
                "custom_variables": big_fields,
            })
            landed = None
            try:
                readback = provider._request("GET", "/leads/", params={"email": q3_email})
                landed = _custom_fields_landed(readback)
            except SmartleadError:
                landed = None
            if landed is None:
                record("q3", f"pushed 25 custom_fields keys; add_lead reported ok={ok}, but "
                            f"the read-back lead carried no countable custom_fields — "
                            f"the cap is still UNKNOWN, not cleared",
                      unresolved=True)
            elif landed >= 25:
                record("q3", f"pushed 25 custom_fields keys; add_lead reported ok={ok}; "
                            f"read-back lead has {landed} custom_fields — no cap observed at 25")
            else:
                record("q3", f"pushed 25 custom_fields keys; add_lead reported ok={ok}; "
                            f"only {landed} landed on read-back — Smartlead silently caps "
                            f"custom_fields at {landed}")
        except Exception as e:
            record_error("q3", e)

        # Q4: a 2-lead lead_list in one request.
        try:
            assert_throwaway(created_id)
            body = {
                "lead_list": [
                    {"email": f"smoke2a-{date.today().isoformat()}@example.com"},
                    {"email": f"smoke2b-{date.today().isoformat()}@example.com"},
                ],
                "settings": {"ignore_global_block_list": False,
                            "ignore_unsubscribe_list": False,
                            "ignore_duplicate_leads_in_other_campaign": False},
            }
            resp = provider._request("POST", f"/campaigns/{created_id}/leads", body)
            record("q4", f"a 2-lead lead_list in one request: {str(resp)[:200]}")
        except Exception as e:
            record_error("q4", e)

        # Q2: campaigns_holding response shape.
        try:
            probe_email = f"smoke-{date.today().isoformat()}@example.com"
            held = provider.campaigns_holding([probe_email])
            record("q2", f"campaigns_holding({probe_email!r}) -> {held} — "
                        f"see _campaign_ids_from_lead for the parse")
        except Exception as e:
            record_error("q2", e)

        # Q5: schedule day numbering. The smoke campaign starts with no
        # schedule at all, and the schedule endpoint 400s on anything less
        # than a complete object — so the FIRST write here has to be a full
        # one (exactly the shape WP13 must use to connect a campaign to the
        # fleet), not a bare `days_of_the_week` patch.
        try:
            assert_throwaway(created_id)
            provider.update_campaign(created_id, {
                "timezone": "Etc/UTC",
                "days_of_the_week": [1],
                "start_hour": "09:00",
                "end_hour": "18:00",
                "min_time_btw_emails": 20,
                "max_new_leads_per_day": 100,
            })
            after = provider.campaign(created_id)
            days = after.schedule.days if after and after.schedule else ()
            record("q5", f"posted a full schedule with days_of_the_week=[1]; read back days={days}")
        except Exception as e:
            record_error("q5", e)

        # Q6: track_settings spelling.
        try:
            assert_throwaway(created_id)
            try:
                provider.update_campaign(created_id, {
                    "track_settings": ["DONT_EMAIL_OPEN", "DONT_LINK_CLICK"]
                })
                spelling = "DONT_EMAIL_OPEN / DONT_LINK_CLICK"
            except SmartleadError:
                provider.update_campaign(created_id, {
                    "track_settings": ["DONT_TRACK_EMAIL_OPEN", "DONT_TRACK_LINK_CLICK"]
                })
                spelling = "DONT_TRACK_EMAIL_OPEN / DONT_TRACK_LINK_CLICK"
            after = provider.campaign(created_id)
            record("q6", f"accepted spelling: {spelling}; read back "
                        f"link_tracking={after.link_tracking if after else '?'} "
                        f"open_tracking={after.open_tracking if after else '?'}")
        except Exception as e:
            record_error("q6", e)

        # Q12: analytics path.
        try:
            rows = [r for r in provider.analytics() if r["campaign_id"] == str(created_id)]
            record("q12", f"resolved analytics path: {provider._analytics_path!r}; "
                         f"row for the smoke campaign: {rows[0] if rows else 'none yet'}")
        except Exception as e:
            record_error("q12", e)

        # unsubscribe_lead is deliberately NEVER called here — it is
        # documented IRREVERSIBLE and this module's own rule is that it is
        # only ever invoked from the path the design names for it.

    finally:
        try:
            assert_throwaway(created_id)
            provider._request("DELETE", f"/campaigns/{created_id}")
            delete_ok = True
            writes.pass_on(smoke_name)
        except Exception as e:
            delete_ok = False
            provider._warn(f"smoke campaign {created_id} could NOT be deleted: {e}. "
                          f"MANUAL CLEANUP NEEDED on the live Smartlead workspace.")
            writes.stop(smoke_name, "smoke:delete_failed", detail=str(e))
            writes.flag(smoke_name, "smoke:leftover_campaign", detail=str(created_id))

    # Q10: real rate limits, measured across every request this run made —
    # never hard-coded, never assumed from either contradicting doc table.
    if provider._rate_limit_headers:
        record("q10", f"observed {len(provider._rate_limit_headers)} response(s) carrying "
                     f"a rate-limit/retry-after header this run: "
                     f"{provider._rate_limit_headers[:3]}")
    else:
        record("q10", "no rate-limit headers observed on any response this run "
                     "(workspace apparently under the real limit) — do not hard-code either "
                     "documented table", unresolved=True)

    ended = now_iso()
    return _finish(provider, ledger, questions, answers, label, started, ended,
                  round_trip_ok=round_trip_ok, delete_ok=delete_ok)


def _finish(provider, ledger, questions, answers, label, started, ended, *,
           round_trip_ok, delete_ok) -> int:
    for i in range(1, 15):
        qid = f"q{i}"
        print(f"{i}. {answers.get(qid, 'UNKNOWN — not attempted')}")
    print(f"evidence: {len(provider._rate_limit_headers)} of this run's responses carried "
         f"a rate-limit/retry-after header; delay round trip "
         f"{'OK' if round_trip_ok else 'FAILED'}; throwaway campaign deleted={delete_ok}")

    balanced = ledger.balanced()
    path, report = write_report(
        tool="ingest", label=label or "smartlead-smoke", ledger=ledger,
        started=started, ended=ended,
        extra={"provider": "smartlead", "answers": answers,
              "rate_limit_headers": provider._rate_limit_headers,
              "round_trip_ok": round_trip_ok, "delete_ok": delete_ok},
    )
    if path:
        print(f"report written: {path}")
    else:
        print(f"report write FAILED: {report.get('run_report_error')}", file=sys.stderr)

    if not balanced:
        return 1
    if round_trip_ok is not True:
        return 1
    if not delete_ok:
        return 1
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--smoke" not in argv:
        print("usage: python3 -m tools.ingest.smartlead --smoke [--label LABEL]", file=sys.stderr)
        return 0
    label = None
    if "--label" in argv:
        i = argv.index("--label")
        if i + 1 < len(argv):
            label = argv[i + 1]
    return _run_smoke(label)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
