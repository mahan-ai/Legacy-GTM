"""
Attio schema management for the account-sweep process (WP2).

Create-only, by design: an Attio option title, once created, can only be
archived by a human in the UI — there is no un-create — so nothing here ever
deletes, renames or archives an attribute or an option. `check` reads the gap,
`apply_schema` fills it, `backfill_slice` stamps the one computed field the
gap enables. All three obey the ledger law from `context/process/e2e-tests.md`:
arrived = passed + len(stopped), every stop carries a reason from a closed
list, and the row is kept, not just the tally.

    python3 -m tools.ingest.schema check
    python3 -m tools.ingest.schema apply
    python3 -m tools.ingest.schema apply --apply
    python3 -m tools.ingest.schema backfill-slice
    python3 -m tools.ingest.schema backfill-slice --apply

TODO(WP1): this module implements its own `balance()` because
`tools/ingest/ledger.py` doesn't exist yet (WP1 is building it in parallel).
Once it lands, swap this local check for `ledger.arrive/pass_on/stop/balance`
rather than keeping two implementations of the same law.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

from .attio import Attio

RUNS_DIR = Path(__file__).parent / "runs"

# ------------------------------------------------------------- the contract

# The attributes this module manages, in creation order: the original eight
# for the sweep process (`companies`/`people`, `context/process/01-crm-schema.md`)
# plus WP11's three on `campaign_enrollments` (`context/process/
# 10-smartlead-migration.md` §3.3). Slugs, titles, types and option titles
# are the contract — copied verbatim from each design doc. `is_multiselect`
# is False for every one of them.
DESIRED: dict[str, list[dict]] = {
    "companies": [
        {
            "api_slug": "sweep_state",
            "title": "Sweep state",
            "type": "select",
            "options": ["Available", "In sequence", "Engaged", "Cooling", "Exhausted", "Blocked"],
            "description": "Where this account sits in the 3-week sweep cycle.",
        },
        {
            "api_slug": "next_sweep",
            "title": "Next sweep",
            "type": "date",
            "options": [],
            "description": "The date this account becomes available to sweep again.",
        },
        {
            "api_slug": "email_convention",
            "title": "Email convention",
            "type": "text",
            "options": [],
            "description": "Learned email pattern for this domain, e.g. first.last, flast, first.",
        },
        {
            "api_slug": "catch_all",
            "title": "Catch-all",
            "type": "select",
            "options": ["Yes", "No", "Unknown"],
            "description": "Does the domain accept any address.",
        },
        # Process upgrade (decisions.md 2026-10-05): people are found once per
        # account and banked; a later sweep picks the next-best person from the
        # bank without searching again.
        {
            "api_slug": "people_found_at",
            "title": "People found at",
            "type": "date",
            "options": [],
            "description": "When the persona people search last ran for this account.",
        },
        # Luka, 2026-10-05: an account searched with nobody found is marked in
        # Attio so the loop never spends time on it again (6 of the 50 proof
        # accounts). 0 = nobody: the planner stops it `accounts:nobody_found`.
        {
            "api_slug": "people_found",
            "title": "People found",
            "type": "number",
            "options": [],
            "description": "Target people the last people search found at this account. 0 = nobody found; the planner skips it. Clear this and People found at to search it again.",
        },
    ],
    "people": [
        {
            "api_slug": "slice",
            "title": "Slice",
            "type": "text",
            "options": [],
            "description": "Function x seniority x approach, e.g. Leasing/L2/sales.",
        },
        {
            "api_slug": "bench",
            "title": "Bench",
            "type": "checkbox",
            "options": [],
            "description": "Found and emailable, not yet sent.",
        },
        {
            "api_slug": "sweep_no",
            "title": "Sweep no",
            "type": "number",
            "options": [],
            "description": "Which sweep of this account the person is reserved for.",
        },
        {
            "api_slug": "hook_status",
            "title": "Hook status",
            "type": "select",
            "options": ["none", "draft", "approved", "rejected"],  # lowercase on purpose
            "description": "State of the personalised hook for this person.",
        },
        # Process upgrade (decisions.md 2026-10-05): the target persona, and the
        # sources that found the person (comma list, e.g. "linkedin, website").
        {
            "api_slug": "persona",
            "title": "Persona",
            "type": "select",
            "options": ["C-suite", "Head of leasing", "Head of operations",
                        "Leasing manager", "Leasing agent"],
            "description": "Target persona from the persona people search.",
        },
        {
            "api_slug": "found_via",
            "title": "Found via",
            "type": "text",
            "options": [],
            "description": "Sources that found this person, comma separated: linkedin, website.",
        },
        {
            "api_slug": "contact_checked_at",
            "title": "Contact checked at",
            "type": "date",
            "options": [],
            "description": "When an email lookup last ran for this person (emails are looked up only for picks).",
        },
        # The mobile-number button (Luka, 2026-10-21): a provenance note
        # for phone_numbers, never a confirmation. "<provider>, $<cost>,
        # <date>, unverified" — see phone_find.py's module docstring for why
        # a found number is never trusted blind (a 2026-10-21 hand test
        # caught a wrong one in 5).
        {
            "api_slug": "phone_source",
            "title": "Phone source",
            "type": "text",
            "options": [],
            "description": "Where phone_numbers' mobile number came from: provider, cost, date. Never a confirmation that the number is correct.",
        },
        # The LinkedIn-finder button (Luka, 2026-10-22): same provenance
        # pattern as phone_source. Unlocks the phone waterfall's `parvenu`
        # step for people banked without a LinkedIn URL.
        {
            "api_slug": "linkedin_source",
            "title": "LinkedIn source",
            "type": "text",
            "options": [],
            "description": "Where the linkedin URL came from: provider, cost, date. Never a confirmation that it's the right person.",
        },
        # R4/R7 (context/process/16-research-driven-allocation.md; Luka
        # 2026-10-05, decisions.md "Send-time variables live on the person as
        # one `send_vars` field": "exactly two new people fields, ever").
        # `tools.ingest.review render` writes both (and `hook_status = draft`
        # when the email changed); dispatch sends `send_vars`' own keys and
        # pushes a personalized email only when `hook_status` is approved for
        # exactly the text in `review_email`. A new variable needs no field.
        {
            "api_slug": "send_vars",
            "title": "Send vars",
            "type": "text",
            "options": [],
            "description": "Every Smartlead variable for this person's next email as one JSON object, plus _campaign (the campaign row it was written for) and _expires_at. Keys starting with _ are never sent.",
        },
        {
            "api_slug": "review_email",
            "title": "Review email",
            "type": "text",
            "options": [],
            "description": "The personalized email for Luka to approve (Hook status): subject and step-1 body with its variables filled. Review only; the send uses Send vars, never this text.",
        },
    ],
    # Three create-only attributes for the Smartlead migration (WP11), copied
    # verbatim from the design doc (`context/process/10-smartlead-migration.md`
    # §3.3, table row 71). Nothing here renames or backfills anything — the
    # pre-existing `campaign_name`, `instantly_campaign_id`, `instantly_lead_id`,
    # `sending_inbox` and `heyreach_campaign_id` attributes on this object are
    # deliberately absent from DESIRED and stay exactly as they are; Instantly
    # history keeps reading from them untouched. `heyreach_campaign_id` is a
    # legacy column: HeyReach retired 2026-09-24 (decisions.md 2026-09-24
    # 17:26), nothing writes it, and only `sweep_completed.py` still reads it.
    "campaign_enrollments": [
        {
            "api_slug": "smartlead_campaign_id",
            "title": "Smartlead campaign id",
            "type": "text",
            "options": [],
            "description": "The Smartlead campaign id for this enrollment, written by dispatch.",
        },
        {
            "api_slug": "smartlead_lead_id",
            "title": "Smartlead lead id",
            "type": "text",
            "options": [],
            "description": "The Smartlead lead id for this enrollment, written by event ingress.",
        },
        {
            # Existing attribute: create-only means the apply only adds the
            # option that is missing ("Never sent", 2026-09-16: an enrollment
            # whose provider push failed after the row was written; dispatch's
            # rollback and enrollment_repair write it; screen.py treats only
            # Active/Paused as in-campaign, so this value releases the person).
            "api_slug": "outcome",
            "title": "Outcome",
            "type": "select",
            "options": ["Active", "Completed - no reply", "Replied - positive", "Replied - negative",
                        "Bounced", "Unsubscribed", "Paused", "Meeting booked", "Never sent"],
            "description": "Sequence lifecycle outcome for this enrollment.",
        },
        {
            # Existing attribute, same create-only posture as `outcome` above:
            # apply only adds an option that is missing. `unipile` is the
            # LinkedIn engine (Unipile + Convex, tools/linkedin/, provider
            # unipile), declared 2026-09-24; dispatch writes it on every
            # LinkedIn enrollment (12-linkedin-engine-prd.md §5.3). The
            # retired LinkedIn vendor's option (see the comment above this
            # object) is no longer declared, and is never deleted or
            # archived — rows already carrying it keep it.
            "api_slug": "provider",
            "title": "Provider",
            "type": "select",
            "options": ["instantly", "smartlead", "unipile"],  # lowercase on purpose, per the design doc
            "description": "Which sending provider this enrollment lives on, written by dispatch.",
        },
        # DS-2 (sales hook x magnet phase 1, CONTEXT.md §3.10, F13): three
        # create-only text attributes for the per-lead sales path. Written
        # once, at push time (`sales_send.enrollment_values`, W4), and never
        # updated after — not even by `set-magnet` (CONTEXT.md §3.14), which
        # rewrites a person's send_vars but leaves an already-created
        # enrollment's ids alone except through its own documented "after
        # dispatch" branch. A referral enrollment banked out of a magnet
        # thread carries X's copy of these three (`referrals.bank_referral`,
        # F16.10).
        {
            "api_slug": "hook_id",
            "title": "Hook id",
            "type": "text",
            "options": [],
            "description": "Outreach Copy hook id of the per-lead sales email this enrollment sent.",
        },
        {
            "api_slug": "magnet_id",
            "title": "Magnet id",
            "type": "text",
            "options": [],
            "description": "Lead magnet id this enrollment offered; never sent twice to a person.",
        },
        {
            "api_slug": "config_version",
            "title": "Config version",
            "type": "text",
            "options": [],
            "description": "Outreach Copy YAML version the email was written from.",
        },
    ],
    # One create-only attribute for the LinkedIn engine (D6/D7,
    # decisions.md 2026-09-17): the mirror's durable receipt key for exact
    # dedupe of a mirrored event, so a retried sweep never double-writes the
    # same provider event as a second `linkedin_activities` row. Everything
    # else on this object predates this module and stays untouched.
    "linkedin_activities": [
        {
            "api_slug": "provider_event_id",
            "title": "Provider event id",
            "type": "text",
            "options": [],
            "description": "Unipile/provider event id for exact dedupe of mirrored LinkedIn activities (D6/D7).",
        },
    ],
}

# Options added to attributes that already exist. Existing options are never
# touched — see test_do_not_touch_existing_options.
DESIRED_EXTRA_OPTIONS: dict[tuple[str, str], list[str]] = {
    ("people", "email_verification"): ["Catch-all"],
}

# The closed reason vocabulary for every STOP this module's write paths
# (apply_schema, backfill_slice) can ever emit — the WP2 reason vocabulary
# (context/process/e2e-tests.md authority), extended by the WP2 review
# fix-up (2026-09-14) with `schema:type_conflict` (finding 3) and the two
# `slice:*_outreach_track` codes that replaced `slice:level_deferred`
# (findings 1 and 4 — see OUTREACH_TRACK_TO_APPROACH below).
# `gate:count_over_3000` is run-level (report["refused"]), never a per-row
# stop, but it is still part of the closed vocabulary this module can emit.
# Adding a new way to stop a row means adding the reason here first.
REASONS = frozenset({
    "schema:already_exists",        # apply: already live, right type, nothing sent
    "schema:archived_conflict",     # apply: slug/title exists but archived — needs a human
    "schema:type_conflict",         # apply: slug exists live but with a different type — needs a human
    "slice:already_set",            # backfill: never overwrite an existing slice
    "slice:no_target_level",        # backfill: target_level blank
    "slice:no_role_type",           # backfill: role_type blank
    "slice:unmapped_role_type",     # backfill: role_type has no function token
    "slice:no_outreach_track",      # backfill: outreach_track blank — research pass hasn't run yet
    "slice:unmapped_outreach_track",# backfill: outreach_track has no approach token (see the map below)
    "gate:count_over_3000",         # backfill: run-level refusal, not a row stop
})

# `check()` is read-only diagnostics, not a write-path decision — it reports
# gaps, it never drops a row from a funnel. Its per-item statuses get their
# own small vocabulary rather than crowding REASONS above, which
# `set(REASONS)` is asserted to equal exactly (test_schema.py:
# test_reason_vocabulary_is_exactly_the_closed_set).
CHECK_REASONS = frozenset({
    "schema:missing",       # check: attribute/option not present
    "schema:archived",      # check: attribute/option present but archived
    "schema:type_mismatch", # check: attribute present, unarchived, but the wrong type
})

FUNCTION = {
    "Operations": "Ops",
    "Property Management": "Ops",
    "Executive / Owner": "Ops",
    "Leasing": "Leasing",
    "Maintenance / Facilities": "Maintenance",
}

# Approach token per slice, read from the person's `outreach_track` — the
# lane. Design authority: decisions.md ("Slice: function x seniority x
# approach") and 04-decision-layer.md's routing table ("approach | lane;
# person `outreach_track` | sales, podcast, mentorship, content").
#
# Four of `outreach_track`'s six live options (01-crm-schema.md:46, pulled
# from the live Attio API) map cleanly onto the four lanes the Campaigns tab
# actually routes. "Advisor" is deliberately left OUT of this map, not
# guessed into "mentorship": it is a live Attio option distinct from
# "Mentorship" in the same field, yet the only two live personalised-lane
# campaigns are literally named `podcast-invite` and `advisor-invite`
# (instantly_setup.py, the 2026-09-08 cross-lane-exclusion incident) while
# every design doc names that second lane "mentorship" and never mentions
# "Advisor" at all. Whether "Advisor" IS "Mentorship" under the campaign's
# old name, or a fifth lane nothing on the Campaigns tab routes yet, is
# Luka's call — see the open issue in this fix-up's notes. A person whose
# `outreach_track` is "Advisor" (or "Not assigned", or anything else not
# below) stops at `slice:unmapped_outreach_track` / `slice:no_outreach_track`
# rather than risk a permanently wrong slice (`slice:already_set` never lets
# this tool correct one later).
OUTREACH_TRACK_TO_APPROACH = {
    "Direct Sale": "sales",
    "Podcast": "podcast",
    "Mentorship": "mentorship",
    "Content advice": "content",
}

_BACKFILL_GATE = 3000


# ------------------------------------------------------------------ helpers

def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _attribute_spec(field: dict) -> dict:
    """Full create body Attio expects. Every key, including the ones that
    look optional — a 400 here gives no help figuring out which was missing.
    """
    return {
        "title": field["title"],
        "description": field["description"],
        "api_slug": field["api_slug"],
        "type": field["type"],
        "is_multiselect": False,
        "is_required": False,
        "is_unique": False,
        "default_value": None,
        "config": {},
    }


def _desired_type(obj: str, slug: str) -> str:
    """The type this module's contract expects for (obj, slug). Every field
    in DESIRED carries its own type explicitly; a slug that appears only in
    DESIRED_EXTRA_OPTIONS (e.g. people.email_verification) has none declared
    there, but is expected to be `select` — holding options is the only
    reason this module ever looks at it.
    """
    for field in DESIRED.get(obj, []):
        if field["api_slug"] == slug:
            return field["type"]
    return "select"


def balance(report: dict) -> bool:
    """`arrived == passed + len(stopped)` for every stage, and every stop
    reason is one of the closed `REASONS`. A report that fails this is never
    persisted — see the CLI.
    """
    stages = report.get("stages")
    if not isinstance(stages, list) or not stages:
        return False
    for stage in stages:
        if not isinstance(stage, dict):
            return False
        arrived, passed, stopped = stage.get("arrived"), stage.get("passed"), stage.get("stopped")
        if not isinstance(arrived, int) or not isinstance(passed, int) or not isinstance(stopped, list):
            return False
        if arrived != passed + len(stopped):
            return False
        for row in stopped:
            if not isinstance(row, dict) or row.get("reason") not in REASONS | CHECK_REASONS:
                return False
    return True


def _option_targets() -> dict[tuple[str, str], list[str]]:
    """Every (object, attribute) pair with desired options, DESIRED's own
    select attributes plus DESIRED_EXTRA_OPTIONS, titles combined.
    """
    out: dict[tuple[str, str], list[str]] = {}
    for obj, fields in DESIRED.items():
        for field in fields:
            if field["options"]:
                out[(obj, field["api_slug"])] = list(field["options"])
    for key, titles in DESIRED_EXTRA_OPTIONS.items():
        out[key] = out.get(key, []) + list(titles)
    return out


# ------------------------------------------------------------------- check

def check(attio: Attio) -> dict:
    """Read-only. One `attributes()` call per object, one `attribute_options()`
    call per desired select attribute that exists. Never writes.
    """
    started = _now()
    attrs_by_obj: dict[str, dict] = {obj: attio.attributes(obj) for obj in DESIRED}

    item_status: dict[str, str] = {}
    attr_stopped: list[dict] = []
    attr_passed = 0
    for obj, fields in DESIRED.items():
        for field in fields:
            slug = field["api_slug"]
            key = f"{obj}.{slug}"
            existing = attrs_by_obj[obj].get(slug)
            if existing is None:
                item_status[key] = "missing"
                attr_stopped.append({"id": key, "reason": "schema:missing"})
            elif existing.get("is_archived"):
                item_status[key] = "archived"
                attr_stopped.append({"id": key, "reason": "schema:archived"})
            elif existing.get("type") != field["type"]:
                item_status[key] = "type_mismatch"
                attr_stopped.append({"id": key, "reason": "schema:type_mismatch"})
            else:
                item_status[key] = "present"
                attr_passed += 1

    opt_status: dict[str, str] = {}
    opt_stopped: list[dict] = []
    opt_passed = 0
    for (obj, slug), titles in _option_targets().items():
        # Extra-option targets may name an attribute outside DESIRED (e.g.
        # people.email_verification) — fetch its attribute record too, one
        # extra attributes() call per such object, none per repeat slug.
        if obj not in attrs_by_obj:
            attrs_by_obj[obj] = attio.attributes(obj)
        attr = attrs_by_obj[obj].get(slug)
        if attr is None:
            attr_state = "missing"
        elif attr.get("is_archived"):
            attr_state = "archived"
        elif attr.get("type") != _desired_type(obj, slug):
            attr_state = "type_mismatch"
        else:
            attr_state = "live"
        existing_opts = attio.attribute_options(obj, slug) if attr_state == "live" else {}
        for title in titles:
            key = f"{obj}.{slug}:{title}"
            if attr_state != "live":
                reason = {
                    "missing": "schema:missing",
                    "archived": "schema:archived",
                    "type_mismatch": "schema:type_mismatch",
                }[attr_state]
                opt_status[key] = attr_state
                opt_stopped.append({"id": key, "reason": reason})
                continue
            opt = existing_opts.get(title)
            if opt is None:
                opt_status[key] = "missing"
                opt_stopped.append({"id": key, "reason": "schema:missing"})
            elif opt.get("is_archived"):
                opt_status[key] = "archived"
                opt_stopped.append({"id": key, "reason": "schema:archived"})
            else:
                opt_status[key] = "present"
                opt_passed += 1

    report = {
        "tool": "schema",
        "run_id": f"schema-check-{started}",
        "started": started,
        "ended": _now(),
        "stages": [
            {"name": "attributes", "arrived": attr_passed + len(attr_stopped),
             "passed": attr_passed, "stopped": attr_stopped},
            {"name": "options", "arrived": opt_passed + len(opt_stopped),
             "passed": opt_passed, "stopped": opt_stopped},
        ],
        "items": {"attributes": item_status, "options": opt_status},
        # A real verdict, not a constant: every attribute present, unarchived
        # and the right type, and every option present and unarchived. A
        # human archiving `people.slice` (or anyone changing a live
        # attribute's type) must turn this False, not print green and exit 0.
        "ok": not attr_stopped and not opt_stopped,
    }
    report["balanced"] = balance(report)
    return report


# ------------------------------------------------------------------- apply

def apply_schema(attio: Attio, apply: bool) -> dict:
    """Create-only, idempotent. Two stages, attributes then options, so an
    option is never attempted before its attribute exists — including one
    created earlier in this same run. `apply` is recorded on the report;
    whether a create actually reaches the network is `attio.dry_run`'s job
    (wired from the CLI as `Attio(dry_run=not args.apply)`), so calling
    `create_attribute`/`create_option` here is always safe to do unconditionally.
    """
    started = _now()
    attrs_by_obj: dict[str, dict] = {obj: attio.attributes(obj) for obj in DESIRED}

    # Two separate sets, not one, because they behave differently in the
    # options stage below: a pre-existing attribute can be asked for its
    # real options; one only just (would be) created this run cannot — in
    # a dry run (`attio.dry_run`) it was never actually created server-side,
    # so `attribute_options()` on it 404s. A brand-new attribute trivially
    # has zero options yet either way, so its options stage never queries
    # the network at all.
    preexisting_live: set[tuple[str, str]] = set()
    newly_created: set[tuple[str, str]] = set()
    # Present, unarchived, but the WRONG type — e.g. `slice` re-created by a
    # human as a select instead of text, or `sweep_no` as text instead of
    # number. Apply cannot fix this (create-only, no type-change path) and
    # must not treat it as `already_exists` or create-only would then PUT a
    # bare string into a select and every merge would fail with no reason
    # code in the vocabulary to describe it — it needs a human, same as an
    # archived conflict.
    type_conflict: set[tuple[str, str]] = set()
    attr_stopped: list[dict] = []
    attr_passed = 0
    any_conflict = False

    for obj, fields in DESIRED.items():
        for field in fields:
            slug = field["api_slug"]
            key = f"{obj}.{slug}"
            existing = attrs_by_obj[obj].get(slug)
            if existing is None:
                attio.create_attribute(obj, _attribute_spec(field))
                newly_created.add((obj, slug))
                attr_passed += 1
            elif existing.get("is_archived"):
                attr_stopped.append({"id": key, "reason": "schema:archived_conflict"})
                any_conflict = True
            elif existing.get("type") != field["type"]:
                type_conflict.add((obj, slug))
                attr_stopped.append({"id": key, "reason": "schema:type_conflict"})
                any_conflict = True
            else:
                preexisting_live.add((obj, slug))
                attr_stopped.append({"id": key, "reason": "schema:already_exists"})

    opt_stopped: list[dict] = []
    opt_passed = 0
    for (obj, slug), titles in _option_targets().items():
        if (obj, slug) not in preexisting_live and (obj, slug) not in newly_created \
                and (obj, slug) not in type_conflict:
            # Attribute outside DESIRED (extra-option target) that we haven't
            # looked up yet, e.g. people.email_verification.
            if obj not in attrs_by_obj:
                attrs_by_obj[obj] = attio.attributes(obj)
            existing = attrs_by_obj[obj].get(slug)
            if existing is not None and not existing.get("is_archived"):
                if existing.get("type") != _desired_type(obj, slug):
                    type_conflict.add((obj, slug))
                else:
                    preexisting_live.add((obj, slug))

        if (obj, slug) in newly_created:
            existing_opts: dict = {}
        elif (obj, slug) in preexisting_live:
            existing_opts = attio.attribute_options(obj, slug)
        else:
            existing_opts = {}

        attribute_live = (obj, slug) in preexisting_live or (obj, slug) in newly_created
        attribute_type_conflict = (obj, slug) in type_conflict
        for title in titles:
            key = f"{obj}.{slug}:{title}"
            if attribute_type_conflict:
                opt_stopped.append({"id": key, "reason": "schema:type_conflict"})
                any_conflict = True
                continue
            if not attribute_live:
                opt_stopped.append({"id": key, "reason": "schema:archived_conflict"})
                any_conflict = True
                continue
            opt = existing_opts.get(title)
            if opt is None:
                attio.create_option(obj, slug, title)
                opt_passed += 1
            elif opt.get("is_archived"):
                opt_stopped.append({"id": key, "reason": "schema:archived_conflict"})
                any_conflict = True
            else:
                opt_stopped.append({"id": key, "reason": "schema:already_exists"})

    report = {
        "tool": "schema",
        "run_id": f"schema-apply-{started}",
        "started": started,
        "ended": _now(),
        "applied": apply,
        "stages": [
            {"name": "attributes", "arrived": attr_passed + len(attr_stopped),
             "passed": attr_passed, "stopped": attr_stopped},
            {"name": "options", "arrived": opt_passed + len(opt_stopped),
             "passed": opt_passed, "stopped": opt_stopped},
        ],
        "no_changes": (attr_passed == 0 and opt_passed == 0),
        "ok": not any_conflict,
    }
    report["balanced"] = balance(report)
    return report


# ------------------------------------------------------------ backfill-slice

def slice_for(person: dict) -> tuple[str | None, str | None]:
    """(slice, stop_reason) for one person record. Pure — no network, so it
    is testable without Attio. Rules applied in order; the first that
    matches wins.

    No level is deferred by construction: every target_level from L1 to L4
    computes a slice once function, level and approach are all known.
    (L4 used to be blanket-deferred here because `approach` was a hardcoded
    "sales" and there was no representable slice for a podcast or mentorship
    person — the WP2 review's findings 1 and 4. Modelling `approach` off the
    real lane fixes both: L4 owners routed to podcast/mentorship now get a
    real slice, and two L3/L4 people at one account in different lanes are
    correctly different slices instead of colliding on `.../sales`.)
    """
    existing = Attio.value(person, "slice")
    if existing:
        return None, "slice:already_set"

    level = Attio.value(person, "target_level")
    if not level:
        return None, "slice:no_target_level"

    role = Attio.value(person, "role_type")
    if not role:
        return None, "slice:no_role_type"
    if role not in FUNCTION:
        return None, "slice:unmapped_role_type"

    track = Attio.value(person, "outreach_track")
    if not track:
        return None, "slice:no_outreach_track"
    if track not in OUTREACH_TRACK_TO_APPROACH:
        return None, "slice:unmapped_outreach_track"

    return f"{FUNCTION[role]}/{level}/{OUTREACH_TRACK_TO_APPROACH[track]}", None


def backfill_slice(attio: Attio, apply: bool) -> dict:
    """Reads the population server-side (never a full walk), computes a
    slice per person, and writes only below the 3,000-row gate. The gate is
    checked against THIS run's own dry count, whether or not `apply` is set —
    a refusal is a correct outcome, not a failure.
    """
    started = _now()
    people = attio.query(
        "people", {"$or": [{"target_level": lvl} for lvl in ("L1", "L2", "L3", "L4")]}
    )

    stopped: list[dict] = []
    writes: list[dict] = []
    for person in people:
        record_id = Attio.record_id(person)
        value, reason = slice_for(person)
        if reason:
            stopped.append({"id": f"person:{record_id}", "reason": reason})
        else:
            writes.append({"id": f"person:{record_id}", "slice": value})

    passed = len(writes)
    report = {
        "tool": "schema",
        "run_id": f"backfill-slice-{started}",
        "started": started,
        "ended": _now(),
        "population": "people with target_level set (L1-L4)",
        "stages": [
            {"name": "slice", "arrived": passed + len(stopped), "passed": passed, "stopped": stopped},
        ],
        "writes": writes,
    }

    if passed >= _BACKFILL_GATE:
        report["refused"] = f"gate:count_over_{_BACKFILL_GATE}"
        report["applied"] = False
        report["ok"] = True  # a refusal is a correct outcome, not a failure
    else:
        report["refused"] = None
        report["applied"] = apply
        report["ok"] = True
        if apply:
            for row in writes:
                record_id = row["id"].split(":", 1)[1]
                attio.merge("people", record_id, {"slice": row["slice"]})

    report["balanced"] = balance(report)
    return report


# ----------------------------------------------------------------------- CLI

def _write_report(label: str, report: dict) -> Path:
    """`<date>-<label>-<HHMMSS>.json`, with a numeric suffix on the rare
    exact-same-second collision.

    A bare `<date>-<label>.json` (no run id, no sequence) let two same-day
    `apply --apply` runs silently overwrite each other's evidence — exactly
    what happened on 2026-09-14: `01-crm-schema.md` credits that day's
    `schema apply --apply` with creating the 8 attributes and 14 options, but
    the surviving report is the SECOND (idempotent) run, `no_changes: true`,
    all 22 items `schema:already_exists` — the creating run's report is gone.
    The time-of-day suffix (derived from the report's own `started`, not a
    fresh clock read) makes that collision the rare case instead of the
    normal one, and the loop below closes even that gap.
    """
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    started = report.get("started") or _now()  # "YYYY-MM-DDTHH:MM:SSZ"
    date_part, _, time_part = started.partition("T")
    stamp = time_part.rstrip("Z").replace(":", "") or "000000"
    base = f"{date_part}-{label}-{stamp}"
    path = RUNS_DIR / f"{base}.json"
    n = 2
    while path.exists():
        path = RUNS_DIR / f"{base}-{n}.json"
        n += 1
    path.write_text(json.dumps(report, indent=2))
    return path


def _print_check_summary(report: dict) -> None:
    attrs, opts = report["stages"][0], report["stages"][1]
    print(
        f"{attrs['arrived']} attributes: {attrs['passed']} present, {len(attrs['stopped'])} missing"
        f" · {opts['arrived']} options: {opts['passed']} present, {len(opts['stopped'])} missing"
    )
    if not report["ok"]:
        gaps = [s["id"] for stage in report["stages"] for s in stage["stopped"]]
        print(f"SCHEMA NOT OK — {len(gaps)} gap(s): {', '.join(gaps)}", file=sys.stderr)


def _print_apply_summary(report: dict) -> None:
    if report["no_changes"]:
        print("nothing to create — schema already matches")
    else:
        attrs, opts = report["stages"][0], report["stages"][1]
        print(f"created {attrs['passed']} attributes, {opts['passed']} options")
    if not report["ok"]:
        conflicts = [
            s["id"] for stage in report["stages"] for s in stage["stopped"]
            if s["reason"] in ("schema:archived_conflict", "schema:type_conflict")
        ]
        print(f"CONFLICT — needs a human decision: {', '.join(conflicts)}", file=sys.stderr)


def _print_backfill_summary(report: dict) -> None:
    passed = report["stages"][0]["passed"]
    if report["refused"]:
        print(f"{passed} people would get a slice — REFUSED ({report['refused']}), nothing written")
    elif report["applied"]:
        print(f"wrote slice for {passed} people")
    else:
        print(f"{passed} people would get a slice (dry run)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m tools.ingest.schema")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    p_apply = sub.add_parser("apply")
    p_apply.add_argument("--apply", action="store_true")
    p_backfill = sub.add_parser("backfill-slice")
    p_backfill.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)

    do_apply = getattr(args, "apply", False)
    attio = Attio(dry_run=not do_apply)

    if args.command == "check":
        report = check(attio)
        label = "schema-check"
    elif args.command == "apply":
        report = apply_schema(attio, do_apply)
        label = "schema-apply" if do_apply else "schema-apply-dry"
    else:
        report = backfill_slice(attio, do_apply)
        label = "backfill-slice" if do_apply else "backfill-slice-dry"

    if not report.get("balanced"):
        print("ERROR: ledger does not balance — refusing to write a report", file=sys.stderr)
        return 1

    print(json.dumps(report, indent=2))
    if args.command == "check":
        _print_check_summary(report)
    elif args.command == "apply":
        _print_apply_summary(report)
    else:
        _print_backfill_summary(report)

    _write_report(label, report)

    if args.command in ("check", "apply") and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
