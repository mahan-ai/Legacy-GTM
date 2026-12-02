"""
Dispatch — the Campaign queue goes out.

Two halves, called as two jobs by a Hive agent (no agent code lives here):

    prepare()   sweep the queue, group into segments, hand the payload over
    execute()   take back `segment key -> [instantly campaign ids]`, enroll, push

**Nothing here knows what an ICP is.** The Hive agent reads Notion itself for
campaign context — that structure changes weekly, and encoding it here would
mean a deploy every time a campaign is added. The only contract between the
agent and this module is an **Instantly campaign id**: stable, and it belongs
to the system we actually push to.

**The queue is the input, not a live eligibility query.** Ingest fills the
`campaign_queue` list from whatever sources arrive (5–10 of them). Dispatch
drains it. "Who is worth contacting" stays in ingest, where the evidence is.

**Overflow is fine.** Everything routed is pushed; Instantly's own limits pace
the sending out over days or weeks. No capacity arithmetic here on purpose —
a second pacer would only disagree with Instantly's.

**Even split is the tie-break.** When the agent hands several campaign ids for
one segment, people are spread evenly across them — an A/B test, not an
ambiguity. One deterministic rule rides on top: **nobody re-enters a use case
they have already been through.** The campaign name's last token is the use
case (`Ops/l3/ops-leader/11-250/triage-escalation` -> `triage-escalation`), so
the person's enrollment history *is* the memory; no agent state needed.

`prepare()` counts people with no verified email but a `linkedin` value as
waiting for LinkedIn (`waiting_for_linkedin`); `execute()` routes them when
the planner assigns them the LinkedIn channel.

**WPL2 (2026-09-16): a second channel, LinkedIn, in the SAME run.**
`context/process/11-linkedin-heyreach.md` holds the still-live channel
rules; `context/process/decisions.md`'s 2026-09-16 18:16 entry (and its
18:18 amendment) is the grill. The segment key stays six parts and never
learns about channel (`segment.py` is deliberately untouched) — one segment
can legitimately hold both an Email person and a LinkedIn person, so
channel is decided PER PERSON (`routing["person_channel"]`) and PER
CAMPAIGN (`routing["channels"]`), never baked into the key.
`Dispatcher.provider` stays the email provider throughout;
`Dispatcher.linkedin_provider` is built lazily, only the first time a
routing table actually names a LinkedIn campaign, so an all-email run never
needs the LinkedIn engine's configuration at all. Every absent lookup in
either map defaults to `'Email'`, so a routing.json with neither key —
every existing hand-written table and every routing.json this file wrote
before 2026-09-16 — behaves byte for byte as it always has.

The LinkedIn provider is always `LINKEDIN_PROVIDER` ("unipile"): the
LinkedIn engine (Unipile + Convex, tools/linkedin/, provider unipile,
`unipile_provider.py` over `tools/linkedin/engine_client`). HeyReach retired
2026-09-24 (decisions.md 2026-09-24 17:26); no configuration selects any
other LinkedIn provider.

PROVIDER CONTRACT for `unipile_provider.py`: dispatch hands
`UnipileProvider.add_lead(cid, lead)` OUR vocabulary —
`{profile_url, first_name, last_name, company_name, email,
custom_variables: {name: value}, engine: {...}}`, the SAME shape `add_lead`
already takes for Email plus the one nested `engine` key
(`engine_order_facts`) — and the provider builds the engine order from it
(context/process/12-linkedin-engine-prd.md §3.2/§3.3). The provider adapts
to us, never the reverse — `lead_payload`'s `channel="LinkedIn"` branch
below builds our vocabulary only.
"""
from __future__ import annotations

import collections
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from .attio import Attio, AttioCreateUnconfirmed, AttioError
from . import events as _events
from . import sales_send
from .account_state import NEVER_SENT_OUTCOME
from .ledger import Ledger, LedgerError
from .normalize import greeting_first_name
from .qualify import load_icp
from .queue import LIST_NAME, LIST_SLUG
from .reasons import FLAGS, PREFLIGHT_CODE, PREFLIGHT_FLAG_CODE, PREFLIGHT_PRECEDENCE, REASONS
from .report import build_report, now_iso, write_report
from .segment import flatten, key_and_facts
from .write import SENDABLE_VERIFICATION

# Silent failures -> Better Stack #bugs (2026-10-24). `observe` is
# tools/observe.py on the CLI and observe.py at the Lambda zip's root.
try:
    from .. import observe
except ImportError:
    import observe

PEOPLE = "people"
ENROLLMENTS = "campaign_enrollments"

# Provider name -> the `campaign_enrollments` text attribute that carries
# THAT provider's campaign id, mirroring `sweep_completed`'s own slug map
# (that module reads across every provider column to find whichever one is
# set; this one picks the single column the CURRENT provider writes).
# `instantly_campaign_id` is Instantly's, created long before this map
# existed; `smartlead_campaign_id` is the create-only Attio attribute WP15's
# schema apply added. `unipile` maps to None: a LinkedIn engine enrollment
# writes NO provider-id column — its `campaign_name` is its identity
# (context/process/12-linkedin-engine-prd.md §5.3 row 1: person, company,
# campaign_name, enrolled_date, channel=LinkedIn, provider=unipile,
# outcome=Active), and the engine's own Attio mirror
# (tools/linkedin/convex/attio.ts) matches on campaign_name.
ENROLLMENT_ID_SLUG: dict[str, str | None] = {
    "instantly": "instantly_campaign_id",
    "smartlead": "smartlead_campaign_id",
    "unipile": None,
}


def enrollment_id_slug(provider_name: str) -> str | None:
    """The `campaign_enrollments` attribute a given provider's campaign id
    lives under, or None for a provider that writes no provider-id column
    (`unipile` — see `ENROLLMENT_ID_SLUG`). Raises ValueError (never the
    bare KeyError) on a provider this map doesn't know, so the error names
    the actual unknown value rather than a raw dict lookup traceback."""
    try:
        return ENROLLMENT_ID_SLUG[provider_name]
    except KeyError:
        raise ValueError(
            f"no enrollment id attribute known for provider {provider_name!r}; "
            f"known providers: {', '.join(sorted(ENROLLMENT_ID_SLUG))}"
        ) from None

# Every campaign must BCC the CRM funnel or its sends never reach Attio's
# email sync (the counters still move via webhooks, so the gap is invisible).
# Field is `bcc_list` — the legacy `bcc` key is always null. Dispatch refuses
# to push into a campaign missing this; the segment stays queued instead.
REQUIRED_BCC = "luka+crm@riverwelldata.com"


# ─────────────────────────────────────────────────────────────────── instantly

from . import provider as sending_provider
from .instantly import Instantly, InstantlyProvider   # noqa: F401 — every existing
                                                        # `from .dispatch import Instantly` keeps
                                                        # working, and test_ingest patches
                                                        # `dispatch.Instantly`


# ──────────────────────────────────────────────────────────────────── sweeping

@dataclass
class Queued:
    """One person waiting in the queue, with their company and list entry."""
    person: dict
    company: dict | None
    entry_id: str | None = None
    # Every queue entry this person holds (`entry_id` included): the 09-15
    # double import queued 85 people twice (bug sweep 2026-10-09 #31).
    entry_ids: tuple[str, ...] = ()

    @property
    def record_id(self) -> str:
        return Attio.record_id(self.person)


@dataclass
class Segment:
    """A group of queued people that route together.

    Segment, never person. Routing per person is unauditable — you cannot
    explain why one lead went one way and an identical one went another — and
    it turns ~30 agent decisions into 2,000.
    """
    key: str
    facts: dict
    people: list[Queued] = field(default_factory=list)

    @property
    def size(self) -> int:
        return len(self.people)


def segment_key(person: dict | None, company: dict | None) -> tuple[str, dict]:
    """The routing key and its facts — see `segment.key_and_facts`.

    Kept as a thin alias because dispatch used to own its own copy, and the two
    definitions had already drifted apart.
    """
    return key_and_facts(person, company)


# The three RESERVED top-level keys in a routing.json: the batch allowlist
# the planner writes (`tools.planner.route.with_people`), and (WPL2,
# 2026-09-16) the two channel maps the planner writes alongside it — none of
# these is a segment key. A real segment key is always six " / "-joined
# parts (`segment.key_and_facts`), so none of these three names can ever
# collide with one.
PEOPLE_KEY = "people"
# {campaign_id: "Email" | "LinkedIn"} — which provider owns a given campaign
# id THIS run. Read by `routing_channels()`; every cid absent from this map
# defaults to "Email", so a routing.json written before WPL2 (no `channels`
# key at all) routes every campaign through the email provider exactly as
# it always did.
CHANNELS_KEY = "channels"
# {person record id: "Email" | "LinkedIn"} — which channel THIS person is
# assigned to this run, from the planner's own per-person routing (why: one
# segment key can legitimately hold both channels' people, since the key
# carries no channel — `person_channel` is how dispatch tells them apart
# without segment.py ever learning the word). Read by
# `routing_person_channels()`; every person absent from this map defaults to
# "Email", the same convention `CHANNELS_KEY` uses.
PERSON_CHANNEL_KEY = "person_channel"
# {person record id: campaign id} — the planner's ONE campaign per pick
# (C6, 2026-10-05 integration pass). Two picks can share a segment key with
# different campaigns (the key carries no seniority and no lane); without
# this map `assign()` would split them evenly over the segment's ids and
# lose the allocator's `Share %` choice. Read by
# `routing_person_campaigns()`; a person absent from it (or a routing.json
# written before it existed) keeps the segment's even split unchanged.
PERSON_CAMPAIGN_KEY = "person_campaign"
# R4 (context/process/16-research-driven-allocation.md, 2026-10-05):
# {person record id: {copy variable name: value}} — the walk facts
# (listing_name, listing_days, l3_first_name, ...) the planner chose this
# pick's row on. Dispatch never sends them from here: `tools.ingest.review
# render` copies them into the person's `send_vars` field, and dispatch
# sends only `send_vars` (Luka 2026-10-05, decisions.md "Send-time variables
# live on the person as one `send_vars` field"), so what goes out is always
# what Luka approved. Read by `routing_person_vars()`.
PERSON_VARS_KEY = "person_vars"
# {person record id: the earliest `expires_at` among that pick's facts} — a
# date `YYYY-MM-DD` (00:00 UTC that day) or an ISO datetime. The render
# writes it into `send_vars` as `_expires_at`. Read by
# `routing_person_vars_expire()`.
PERSON_VARS_EXPIRE_KEY = "person_vars_expire"
# A RESERVED routing key whose value is ignored. Routing files written
# before 2026-09-24 may carry `"linkedin_provider": ...` (it once picked the
# run's LinkedIn provider); `normalize_routing` still skips it so such a
# file never reads it as a segment key, and nothing reads its value — the
# LinkedIn provider is always `LINKEDIN_PROVIDER` below. A real segment key
# (always six " / "-joined parts) can never collide with it.
LINKEDIN_PROVIDER_KEY = "linkedin_provider"
# The one LinkedIn provider: the LinkedIn engine (Unipile + Convex,
# tools/linkedin/, provider unipile). Every campaign the routing's
# `channels` map marks "LinkedIn" goes here; no configuration can select
# any other LinkedIn provider. HeyReach retired 2026-09-24 (decisions.md
# 2026-09-24 17:26).
LINKEDIN_PROVIDER = "unipile"
# `execute(scope=...)` / `--scope`: which part of the queue a run reads.
# "batch" loads only the routing's `people` (the default); "queue" loads
# every queued person, the pre-2026-10-16 read. See `execute`'s docstring.
SCOPES = ("batch", "queue")


def normalize_routing(routing: dict) -> dict[str, dict]:
    """Accept both routing shapes the agent may send.

        {"<segment>": ["cid", ...]}                          plain
        {"<segment>": {"campaigns": [...], "require": [...]}} with required vars

    `require` carries the campaign's **Required variables** from Notion. The
    agent copies them across; nothing here reads Notion.

    A `"people": [record id, ...]` entry alongside the segments is the
    planner's batch allowlist and is NOT a segment: it is skipped here and
    read separately by `routing_people()`. Accepting a routing dict with or
    without it is the backward-compatible half of the 25-account rule — a
    hand-written routing keeps working untouched. `"channels"` and
    `"person_channel"` (WPL2) are two more reserved keys, skipped here the
    same way and read separately by `routing_channels()` /
    `routing_person_channels()`. `"linkedin_provider"`
    (`LINKEDIN_PROVIDER_KEY`) is skipped too, and its value is ignored.
    `"person_vars"` and `"person_vars_expire"` (R4) are skipped the same
    way; only `tools.ingest.review` reads them (`routing_person_vars()` /
    `routing_person_vars_expire()`).
    """
    out: dict[str, dict] = {}
    for key, value in (routing or {}).items():
        if key in (PEOPLE_KEY, CHANNELS_KEY, PERSON_CHANNEL_KEY, PERSON_CAMPAIGN_KEY,
                   PERSON_VARS_KEY, PERSON_VARS_EXPIRE_KEY, LINKEDIN_PROVIDER_KEY):
            continue
        if isinstance(value, dict):
            out[key] = {
                "campaigns": [c for c in (value.get("campaigns") or []) if isinstance(c, str)],
                "require": [v for v in (value.get("require") or []) if isinstance(v, str)],
            }
            # Optional (planner, 2026-10-05): each campaign's OWN required
            # vars, so a segment shared by two rows never holds one row's
            # people on the other row's variables. Absent = `require` alone.
            by_cid = value.get("require_by_campaign")
            if isinstance(by_cid, dict):
                out[key]["require_by_campaign"] = {
                    str(c): [v for v in (vs or []) if isinstance(v, str)]
                    for c, vs in by_cid.items() if isinstance(vs, list)}
        else:
            out[key] = {"campaigns": [c for c in (value or []) if isinstance(c, str)],
                        "require": []}
    return out


def routing_people(routing: dict) -> set[str] | None:
    """The batch allowlist, or None when the routing carries no `people` key.

    None means "unbounded", the pre-2026-09-15 behaviour: every queue entry
    whose segment is in the table is routed. A set — even an empty one —
    means the planner bounded this run to exactly those Attio person record
    ids, and everyone else in the queue stops `dispatch:not_in_batch`.

    None and `[]` are deliberately different answers, so "the planner picked
    nobody" can never be read as "route the whole queue".
    """
    if not isinstance(routing, dict) or PEOPLE_KEY not in routing:
        return None
    value = routing.get(PEOPLE_KEY)
    if value is None:
        return None
    return {r for r in (value or []) if isinstance(r, str) and r}


def routing_channels(routing: dict) -> dict[str, str]:
    """{campaign_id: "Email" | "LinkedIn"} from `routing["channels"]`, or
    `{}` when the key is absent or not a dict. `{}` is deliberately the same
    answer as "no `channels` key at all" — every lookup against this map
    defaults to `'Email'` at the call site (`Dispatcher.channel_for`), so a
    routing.json with no `channels` key routes every campaign id through the
    email provider exactly as it did before WPL2. A value that is not
    literally `"Email"` or `"LinkedIn"` is dropped rather than trusted —
    this map picks a PROVIDER, and a typo silently picking a vendor nobody
    intended is worse than falling back to the documented default."""
    if not isinstance(routing, dict):
        return {}
    value = routing.get(CHANNELS_KEY)
    if not isinstance(value, dict):
        return {}
    return {str(k): v for k, v in value.items() if v in ("Email", "LinkedIn")}


def routing_person_channels(routing: dict) -> dict[str, str]:
    """{person record id: "Email" | "LinkedIn"} from
    `routing["person_channel"]`, or `{}` on the same terms as
    `routing_channels()` above — absent, not-a-dict, or an invalid value all
    fall back to `{}`/`'Email'` at the call site
    (`person_channels.get(record_id, "Email")`), never a silent guess at a
    channel nobody actually assigned. This is the planner's per-person
    assignment `context/process/11-linkedin-heyreach.md` §1 describes: one
    segment key can hold both an Email and a LinkedIn person, since the key
    itself carries no channel (`segment.py` is deliberately unchanged)."""
    if not isinstance(routing, dict):
        return {}
    value = routing.get(PERSON_CHANNEL_KEY)
    if not isinstance(value, dict):
        return {}
    return {str(k): v for k, v in value.items() if v in ("Email", "LinkedIn")}


def routing_person_campaigns(routing: dict) -> dict[str, str]:
    """{person record id: campaign id} from `routing["person_campaign"]`, or
    `{}` when the key is absent or not a dict (every person then keeps the
    segment's even split, exactly as before the map existed). Non-string
    or blank values are dropped rather than trusted."""
    if not isinstance(routing, dict):
        return {}
    value = routing.get(PERSON_CAMPAIGN_KEY)
    if not isinstance(value, dict):
        return {}
    return {str(k): v for k, v in value.items() if isinstance(v, str) and v}


def routing_person_vars(routing: dict) -> dict[str, dict[str, str]]:
    """{person record id: {variable name: value}} from
    `routing["person_vars"]`, or `{}` when the key is absent or not a dict.
    Values go out as strings (the email providers take scalars only, as
    `flatten` guarantees); a blank or non-scalar value is dropped rather
    than sent, so it can never blank out a fact `flatten()` would fill."""
    if not isinstance(routing, dict):
        return {}
    value = routing.get(PERSON_VARS_KEY)
    if not isinstance(value, dict):
        return {}
    out: dict[str, dict[str, str]] = {}
    for rid, facts in value.items():
        if not isinstance(facts, dict):
            continue
        kept = {str(k): str(v).strip() for k, v in facts.items()
                if isinstance(v, (str, int, float)) and not isinstance(v, bool)
                and str(v).strip()}
        if kept:
            out[str(rid)] = kept
    return out


def routing_person_vars_expire(routing: dict) -> dict[str, str]:
    """{person record id: expires_at} from `routing["person_vars_expire"]`,
    or `{}`. Kept verbatim for `fact_expired` to judge (an unreadable value
    counts as expired there); only an explicit null is dropped. A pick with
    no entry carries no expiring fact (`l3_first_name` alone, say)."""
    if not isinstance(routing, dict):
        return {}
    value = routing.get(PERSON_VARS_EXPIRE_KEY)
    if not isinstance(value, dict):
        return {}
    return {str(k): v for k, v in value.items() if v is not None}


def parse_expiry(value) -> datetime | None:
    """`YYYY-MM-DD` as 00:00 UTC that day, or an ISO datetime (a naive one
    read as UTC). None for anything else."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        if len(text) == 10:
            d = date.fromisoformat(text)
            return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def fact_expired(expires_at, now: datetime) -> bool:
    """R1: a fact is valid while now < expires_at. True at or after it, and
    for an expiry that cannot be read (fail closed: a fact whose freshness
    is unknown is never sent)."""
    when = parse_expiry(expires_at)
    return when is None or now >= when


# R4/R7 as Luka confirmed them (decisions.md 2026-10-05, "Send-time
# variables live on the person as one `send_vars` field": "Yes, build it").
# Exactly two person fields (`schema.DESIRED`): `send_vars`, a JSON object
# of every per-pick variable plus `_campaign` (the campaign row name it was
# written for) and `_expires_at` (the earliest R1 `expires_at` among its
# facts); and `review_email`, the rendered email Luka reads. `hook_status`
# stays the one approval switch. `tools.ingest.review render` writes all
# three; dispatch only reads them, and its gate is `review.push_hold`.
SEND_VARS = "send_vars"
REVIEW_EMAIL = "review_email"
HOOK_STATUS = "hook_status"
DRAFT, APPROVED, REJECTED = "draft", "approved", "rejected"
SV_CAMPAIGN, SV_EXPIRES = "_campaign", "_expires_at"
# The per-pick variables the planner supplies (`tools/planner/models.py`
# WALK_FACT_NAMES: the R1 account facts plus `l3_first_name`). Copy that
# uses any of them is personalized by research: its values come only from
# `send_vars`, and it pushes only once Luka approved that exact text.
PICK_VARS = ("listing_category", "listing_name", "listing_days", "l3_first_name")


def uses_pick_vars(copy_vars) -> bool:
    """R7: the campaign's copy uses a per-pick variable (`PICK_VARS`). Copy
    personalized by {{outreach_hook}} alone keeps today's rule, pre-flight's
    `gate:hook_not_approved`, and is never held here."""
    return any(v in PICK_VARS for v in (copy_vars or ()))


def read_send_vars(person: dict | None) -> dict:
    """The person's `send_vars` as a dict; `{}` when blank, not JSON, or
    not a JSON object."""
    text = Attio.value(person or {}, SEND_VARS)
    if not isinstance(text, str) or not text.strip():
        return {}
    try:
        value = json.loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def send_vars_for(person: dict | None, campaign_name: str | None) -> dict:
    """`read_send_vars(person)` when it was written for `campaign_name`
    (its `_campaign`), else `{}`: variables written for another campaign,
    an earlier cycle's email say, never ride this one (R4)."""
    sv = read_send_vars(person)
    return sv if campaign_name and sv.get(SV_CAMPAIGN) == campaign_name else {}


def sendable(send_vars: dict | None) -> dict[str, str]:
    """What `send_vars` sends: every key not starting with `_`, scalar
    values as trimmed strings. A blank is dropped, so it can never blank out
    a fact `flatten()` would fill."""
    return {str(k): str(v).strip() for k, v in (send_vars or {}).items()
            if not str(k).startswith("_") and isinstance(v, (str, int, float))
            and not isinstance(v, bool) and str(v).strip()}


def narrow_to_person(cids: list[str], record_id: str,
                     person_campaigns: dict[str, str]) -> list[str]:
    """The campaign ids THIS person may be offered: the segment's live ids
    on their channel, narrowed to their one planner-chosen campaign when
    `person_campaign` names one. A named campaign that is not among `cids`
    (it failed the campaign gate, or belongs to another channel) leaves
    nothing — the person is never re-routed to a campaign the allocator did
    not choose for them."""
    chosen = person_campaigns.get(record_id)
    if chosen is None:
        return list(cids)
    return [chosen] if chosen in cids else []


def people_order(routing: dict) -> list[str] | None:
    """The `people` list's own order, first-occurrence deduped — never
    resorted. `routing_people()` above answers "who is in the batch"; this
    answers "in what order", which `--max-push` (2026-09-16, decisions.md's
    Pilot plan) needs and nothing else did before it. `None` on the same
    terms as `routing_people()`: no `people` key at all, or an explicit
    `null` — there is no routing-file order to use, and the caller (`execute`)
    falls back to the queue's own sweep order instead."""
    if not isinstance(routing, dict) or PEOPLE_KEY not in routing:
        return None
    value = routing.get(PEOPLE_KEY)
    if value is None:
        return None
    seen: set[str] = set()
    out: list[str] = []
    for r in (value or []):
        if isinstance(r, str) and r and r not in seen:
            seen.add(r)
            out.append(r)
    return out


def _email(person: dict) -> str | None:
    entries = (person.get("values") or {}).get("email_addresses") or []
    return entries[0].get("email_address") if entries else None


def _names(person: dict) -> tuple[str, str]:
    """(greeting first name, last name). The first name is
    `normalize.greeting_first_name`: "C David Barton" is greeted "David",
    never "C"; '' when no usable name is left, which pre-flight holds
    (`preflight:no_first_name`)."""
    entries = (person.get("values") or {}).get("name") or []
    first = greeting_first_name(entries[0]) if entries else ""
    last = (entries[0].get("last_name") or "") if entries else ""
    return first, last


def _email_ok(person: dict) -> bool:
    # decisions.md + write.SENDABLE_VERIFICATION: Verified AND Catch-all are
    # both sendable (Catch-all capped at one per account per cycle — see
    # `preflight.judge_batch`'s `catch_all_kept`). A literal-"Verified"-only
    # check here made `gate:catch_all_cap` unreachable: every Catch-all
    # person was dropped right here, before routing, and failed
    # `preflight:email` a second time if reached directly (WP6b review).
    return (Attio.value(person, "email_verification") in SENDABLE_VERIFICATION
            and bool(_email(person)))


# ──────────────────────────────────────────────── what the copy actually sees

# Instantly renders four lead fields under names of its OWN; everything else
# in an email is a custom variable, matched on the exact spelling the copy
# uses. `segment.flatten` speaks Attio slugs (`name`, `company_name`), which
# is a different vocabulary — and the missing-variable guard used to check
# the Campaigns tab's Required names against it. On 2026-09-15 that held 21
# of 21 leads on `firstName, companyName`, two variables dispatch had been
# sending all along as built-in fields, while a copy writing {{location}}
# would have rendered a hole with the guard perfectly satisfied. Both halves
# now resolve against the PAYLOAD, which is the only thing Instantly sees.
#
# Review fix (2026-09-16): WP12's `copy_doc.VAR_RENAMES` rewrote every
# Smartlead campaign's copy to `{{first_name}}`/`{{last_name}}`/
# `{{company_name}}` — Instantly's own spelling, renamed to Smartlead's.
# This map only ever knew Instantly's spellings, so on Smartlead
# `resolve_required` fell through to `custom_variables`, which never
# carries those keys (`segment.flatten` emits the Attio slug `name`, a
# single full-name string, never split `first_name`/`last_name` fields) —
# every routed lead held `push:missing_variable` the moment a campaign
# pre-flight actually passed. Both spellings now resolve to the exact same
# payload fact; a campaign's copy is free to use either vendor's naming.
BUILTIN_VARS = {
    "firstName": "first_name",
    "lastName": "last_name",
    "companyName": "company_name",
    "email": "email",
    "first_name": "first_name",
    "last_name": "last_name",
    "company_name": "company_name",
}

# The equivalent gap for the fields `smartlead.PROMOTED_FIELDS` pulls out of
# `custom_variables` at push time (design §1.1 row 6) — a campaign's copy
# may reference the Smartlead-promoted name while the fact only ever
# arrived under one of the OTHER spellings that map lists as a candidate.
# Deliberately the identical source tuples as `smartlead.PROMOTED_FIELDS`,
# copied rather than imported (this guard judges the payload before any
# vendor sees it, and duplicating a small table here is what keeps dispatch
# provider-agnostic rather than importing vendor code) — keep the two in
# sync if either changes. Only `location` is missing from this table: it
# already resolves on its own (`segment.LOCATION_VAR`, emitted directly).
CUSTOM_VAR_ALIASES = {
    "website": ("website", "company_domain", "domain"),
    "linkedin_profile": ("linkedin_profile", "linkedin", "linkedin_url"),
    "phone_number": ("phone_number", "phone"),
}


# WPL2 (2026-09-16): the ONLY custom variables a LinkedIn payload carries
# beyond the built-ins (see `lead_payload`'s `channel="LinkedIn"` branch).
# `sender_first_name` is deliberately NOT in this tuple — it is the SEAT's
# first name, taken from the campaign's assigned seat
# (`preflight.judge_campaign`'s `sender_first_name`, rendered into the
# order at pre-flight), never a lead fact dispatch has any business sending
# (`preflight.NON_LEAD_COPY_TOKENS` carries the matching exclusion so the
# required-variable guard never demands it from a lead).
LINKEDIN_CUSTOM_VARS = ("outreach_hook",)


def lead_payload(person: dict, company: dict | None,
                 variables: dict[str, str] | None = None, *,
                 channel: str = "Email", engine: dict | None = None,
                 send_vars: dict | None = None, per_lead: bool = False) -> dict:
    """The exact body the provider's `add_lead` posts for this person, in
    OUR vocabulary (see this module's own docstring, "PROVIDER CONTRACT").

    Built first and judged second, so the guard can never disagree with the
    push about what this lead carries. `variables` overrides the custom
    variables a caller would otherwise compute (a caller that already built
    them); it is never a way to send a different set than the guard read.

    `channel="Email"` (the default) reproduces today's payload byte for
    byte: the full `flatten()` set as `custom_variables`, less the two R4/R7
    person fields (`send_vars`, `review_email`), which never ride a send as
    themselves. `channel=
    "LinkedIn"` (WPL2) adds two things on top of the SAME built-in fields —
    `profile_url` from `Attio.value(person, 'linkedin')`, taken VERBATIM,
    never canonicalised (a `www.` prefix must survive a push byte-for-byte —
    `01-crm-schema.md` — and canonicalising it here the way
    `preflight.linkedin_key` does for MEMBERSHIP MATCHING would silently
    change what actually gets sent), and `"channel": "LinkedIn"` — and
    REPLACES the custom-variable set with a reduced one: `first_name` and
    `company_name` read back off this payload's own built-in fields (never
    re-derived), plus `outreach_hook` from `flatten()` when the person
    actually has one (`LINKEDIN_CUSTOM_VARS`). The LinkedIn copy has no use
    for the other ~25 keys `flatten()` would otherwise send, and a smaller
    set is one less thing to drift from what the approved LinkedIn copy
    actually references.

    `engine` (WPU9): ONE additive nested key, `payload['engine']`, set
    verbatim to whatever dict the caller hands in — never built here. The
    caller (`Dispatcher.execute`'s push loop) passes one for every
    LinkedIn-channel push (the LinkedIn engine's order facts); every Email
    call site never passes it at all, so `payload['engine']` simply does
    not exist on their output (the existing payload-shape assertions in
    `test_dispatch_cap.py` never move). This function has no opinion on
    what the dict contains — that is `Dispatcher`'s own order-build, using
    the facts `preflight.judge_lead`
    already carried onto the `Lead` (recipient timezone/state, the
    rendered steps) plus what the judged campaign dict itself carries
    (sender ids, sender first name).

    `send_vars` (R4, 2026-10-05): the person's `send_vars` for THIS
    campaign (`send_vars_for`). Its sendable keys (`sendable`: never the `_`
    ones) are merged into `custom_variables` on either channel, winning
    over `flatten()` (or `variables`) on a name clash: they are the values
    the email Luka approved was rendered with. `resolve_required` reads them
    from here like any other custom variable. None or `{}` leaves the
    payload exactly as before.

    `per_lead` (sales hook x magnet, 2026-10-26; Email only): the 4 lead
    variables and nothing else, `sales_send.per_lead_vars(review_email,
    send_vars)` exactly: the subject and body Luka approved, split from the
    person's `review_email`, plus emails 2-3 from `send_vars`. Plain text,
    no `flatten()` set, no `_` keys; HTML is added only at the Smartlead
    boundary (`smartlead.lead_body`). Every other call is unchanged.
    """
    first, last = _names(person)
    company_name = (Attio.value(company, "name") if company else None) or ""
    payload = {
        "email": _email(person) or "",
        "first_name": first,
        "last_name": last,
        "company_name": company_name,
    }
    if per_lead and channel != "LinkedIn":
        payload["custom_variables"] = sales_send.per_lead_vars(
            Attio.value(person, REVIEW_EMAIL), send_vars)
        return payload
    if channel == "LinkedIn":
        payload["profile_url"] = Attio.value(person, "linkedin") or ""
        payload["channel"] = "LinkedIn"
        if variables is not None:
            payload["custom_variables"] = variables
        else:
            full = flatten(person, company)
            reduced = {"first_name": first, "company_name": company_name}
            for name in LINKEDIN_CUSTOM_VARS:
                value = full.get(name)
                if value:
                    reduced[name] = value
            payload["custom_variables"] = reduced
        if engine is not None:
            payload["engine"] = engine
    else:
        if variables is None:
            # R4/R7: the JSON bundle and the rendered email are never lead
            # fields themselves; `send_vars` rides only as its own keys.
            variables = {k: v for k, v in flatten(person, company).items()
                         if k not in (SEND_VARS, REVIEW_EMAIL)}
        payload["custom_variables"] = variables
    extra = sendable(send_vars)
    if extra:
        payload["custom_variables"] = {**payload["custom_variables"], **extra}
    return payload


_LI_PUBLIC_ID_RE = None  # set just below; keeps `re` import scoped to this one use


def _public_identifier_from_url(url: str | None) -> str | None:
    """The vanity slug out of a LinkedIn profile URL
    (`https://www.linkedin.com/in/satyanadella/` -> `satyanadella`) —
    PRD §9.6's `public_identifier` fact. Never touches `profile_url`
    itself, which stays verbatim everywhere else in this module; this only
    reads one path segment back out of it. `None` for anything that
    doesn't match — never a guess."""
    global _LI_PUBLIC_ID_RE
    if _LI_PUBLIC_ID_RE is None:
        import re as _re
        _LI_PUBLIC_ID_RE = _re.compile(r"linkedin\.com/in/([^/?#]+)", _re.IGNORECASE)
    if not url:
        return None
    m = _LI_PUBLIC_ID_RE.search(url)
    return m.group(1).strip("/") if m else None


def engine_order_facts(lead, campaign: dict) -> dict:
    """The Unipile engine order's own raw material (WPU9, PRD §3.2/§3.3) —
    everything `unipile_provider.add_lead` needs to compute the
    deterministic `orderKey` (`sha256` of campaignId/personId/seatId/the
    rendered body hashes, `engine_client.order_key`) and post a fully
    rendered order. Built entirely from facts `preflight.judge_lead`
    already carried onto `lead` (the recipient timezone/state, the
    rendered steps) plus what `preflight.judge_campaign`'s own judged dict
    carries (`sender_ids`, `sender_first_name`, `schedule`) — never a
    second live fetch.

    `person_id` and `attio_record_id` are the SAME Attio person record id
    today (PRD: "the engine holds no email address" — Attio's own id is
    the only identity either side has); kept as two separate keys because
    the engine's own `enrollments` schema keeps them as two fields.
    `seat_id` is the campaign's single assigned sender (LinkedIn campaigns
    are dedicated to one seat each, decisions.md 2026-09-17) — `None` when
    the campaign judge found none, which `preflight.judge_campaign`'s own
    `no_seat`/`seat_cannot_pace` blocking codes would already have held
    this lead for, before this function is ever called for real.
    `variant_index` is the invite step's own index — `render_linkedin`
    assigns per person, deterministically, so a retry always lands the
    same variant. `steps` carries rendered TEXT only; the provider computes
    each step's own `bodyHash` (never sha256 — `engine_client.body_hash`
    is FNV-1a over UTF-16 code units) and the order's immutable hash — this
    function's job stops at handing over what was actually rendered.

    `campaign_window` is reshaped here into the exact
    `{startLocal, endLocal, days, source}` `orderValidator`/
    `parseCampaignWindow` require (tools/linkedin/convex/http.ts,
    orders.ts) — `campaign["schedule"]` (`preflight.judge_campaign`'s own
    JSON-safe copy of `Campaign.schedule`) carries `start`/`end`/
    `timezone`/`days`/`source` under OUR field names, never the engine's
    wire spelling; `None` when the schedule itself is absent, or when it
    is missing a piece `parseCampaignWindow` requires — `_build_order`'s
    own `_REQUIRED_ENGINE_FIELDS` check then raises rather than ever
    submitting an order the engine would 400 anyway (review finding,
    WPU9)."""
    seat_ids = campaign.get("sender_ids") or []
    sched = campaign.get("schedule") or {}
    campaign_window = None
    if sched.get("start") and sched.get("end") and sched.get("source") in ("tab", "default"):
        campaign_window = {
            "startLocal": sched["start"],
            "endLocal": sched["end"],
            "days": list(sched.get("days") or []),
            "source": sched["source"],
        }
    return {
        "person_id": lead.record_id,
        "attio_record_id": lead.record_id,
        "public_identifier": _public_identifier_from_url(Attio.value(lead.person, "linkedin")),
        "profile_url": Attio.value(lead.person, "linkedin") or "",
        "seat_id": seat_ids[0] if seat_ids else None,
        "variant_index": lead.rendered_steps[0].variant_index if lead.rendered_steps else 0,
        "note_requires_hook": lead.needs_hook,
        "recipient_timezone": lead.recipient_timezone,
        "recipient_tz_source": lead.recipient_tz_source,
        "recipient_state": lead.recipient_state,
        "campaign_window": campaign_window,
        "steps": [{"step_id": s.step_id, "text": s.text} for s in lead.rendered_steps],
    }


def resolve_required(payload: dict, name: str) -> str:
    """What the vendor will render for `{{name}}` given this payload.

    A built-in lead field under either vendor's own name (`firstName` or
    `first_name` -> `first_name`), else a custom variable under a name a
    vendor promotes it to (`CUSTOM_VAR_ALIASES`, first alias present wins),
    else the custom variable spelled exactly that way. Empty string means
    the copy would show a hole — the ONE definition of "missing", shared by
    dispatch's push guard and `preflight`'s hook check so a lead is never
    held twice for the same absent fact.
    """
    builtin = BUILTIN_VARS.get(name)
    if builtin:
        value = payload.get(builtin)
        return str(value).strip() if value is not None else ""
    custom = payload.get("custom_variables") or {}
    for alias in CUSTOM_VAR_ALIASES.get(name, (name,)):
        value = custom.get(alias)
        if value not in (None, ""):
            return str(value).strip()
    return ""


def missing_required(payload: dict, required) -> list[str]:
    """The required variables this payload cannot fill, in the order asked."""
    return [v for v in (required or []) if not resolve_required(payload, v)]


# Enrollments written before the 2026-09-15 rename still carry the old
# campaign names; their last token must mean the same use case as the tab's,
# or a person who sat in `PM/2026-09/podcast-invite` would be offered the
# podcast lane again as if new.
LEGACY_USE_CASE = {
    "podcast-invite": "podcast",
    "advisor-invite": "mentorship",
    "dom-owner-report": "owner-report",
}


def use_case_token(campaign_name: str | None) -> str | None:
    """`Ops/l3/ops-leader/11-250/triage-escalation` -> `triage-escalation`.
    Close-era names ("PM list all in one") have no slash and yield None —
    history from before the naming convention can't block anything. Legacy
    lane names map through LEGACY_USE_CASE.

    WPL2 (2026-09-16): a name starting with `li/` (a LinkedIn campaign,
    `campaign_reconcile`'s five-token grammar
    `li/<approach>/<level>/<persona>/<note|no-note>`) yields the SECOND
    token — the lane — never the last. `li/podcast/L4/Owner/no-note` and
    `li/podcast/L4/Owner/note` both give `podcast`: the tab's column H gives
    both the note and no-note variant of a lane the SAME use case, because
    they are one A/B test of one offer, not two offers. Without this, a
    person's enrollment history would record `no-note` (or `note`) as the
    use case, and the exact same person could be pitched the SAME offer
    twice — once by email, once again on LinkedIn — never caught by the
    re-touch rule below. This deliberately ties LinkedIn and email variants
    of one lane to a single use case; if Luka wants the channels'
    re-touch memory independent instead, dropping this branch (falling
    straight through to the generic last-token rule below, which would then
    read `note`/`no-note` as the use case) is the one-line reversal."""
    if not campaign_name or "/" not in campaign_name:
        return None
    parts = campaign_name.rstrip("/").split("/")
    if parts[0].strip().lower() == "li" and len(parts) > 1:
        token = parts[1].strip().lower() or None
    else:
        token = parts[-1].strip().lower() or None
    token = LEGACY_USE_CASE.get(token, token) if token else None
    # Sales hook x magnet (2026-10-25): the 4 per-level `.../magnet`
    # campaigns are one lane carrying many offers; the re-touch memory keys
    # on the magnet id (`_history`'s `magnets`), never on this token, or
    # every magnet would read as one offer already tried.
    return None if token == sales_send.MAGNET_TOKEN else token


def required_for(entry: dict, cid: str, campaigns: dict) -> list[str]:
    """The full Required set for ONE segment-entry's use of `cid`: that
    entry's own tab `require` union what `cid`'s own copy references
    (`preflight.copy_required_vars`, already computed when the campaign was
    judged — `campaigns[cid]["copy_required_vars"]`, no second fetch).

    Computed per (segment, campaign) pair, never aggregated across every
    segment that happens to route to the same campaign id: a campaign's
    Required set is a property of its OWN copy and the ONE routing row
    asking for it, not of every other row that reuses the id (two routing
    entries can legitimately declare different `require` lists for the same
    campaign — a fixture reusing one campaign id across segments is the
    common case in tests, and each segment's own declared facts must stay
    its own).
    """
    copy_vars = set(campaigns.get(cid, {}).get("copy_required_vars") or [])
    by_cid = entry.get("require_by_campaign") or {}
    declared = by_cid[cid] if cid in by_cid else (entry.get("require") or [])
    return sorted(set(declared) | copy_vars)


def cannot_go(person: dict, company: dict | None, tried: set[str],
              options: list[tuple[str, str]],
              required_by_cid: dict[str, list[str]], *,
              send_vars: dict | None = None) -> str | None:
    """Why execute will drop this person before the push, known before the
    lead gate runs: every option's use case already tried (`assign` would
    return None), or every live option is missing a Required variable.
    Pre-flight's one-per-company rule must not let such a person claim the
    company slot, or the colleague behind them is held for someone who never
    goes, run after run.

    `required_by_cid` maps each option's campaign id to ITS OWN required
    set — the routing table's `require` union what that campaign's copy
    actually uses (`execute`'s own `required_by_cid`, the same union the
    push guard judges below). A person short of a fact only ONE option's
    copy needs can still go via another option, so this only calls someone
    blocked when EVERY live option would hold them — the same verdict the
    guard would reach whichever option `assign` eventually picks.

    `send_vars` (R4) is the person's `send_vars` for the campaign they are
    routed to, judged present here exactly as the push guard will judge
    them, so a pick routed on its listing facts still claims its company
    slot.
    """
    if all(token and token in tried for _, token in options):
        return "exhausted"
    payload = lead_payload(person, company, send_vars=send_vars)
    if options and all(missing_required(payload, required_by_cid.get(cid, []))
                       for cid, _ in options):
        return "missing_variables"
    return None


def assign(people_tried: list[set[str]], options: list[tuple[str, str]]) -> list[str | None]:
    """Even split with the re-touch rule, as a pure function so it's testable.

    people_tried: per person, the use-case tokens they've already been through.
    options: (campaign_id, use_case_token) pairs the agent chose for the segment.
    Returns a campaign id per person, or None when every option is exhausted.
    Balances by picking the least-loaded eligible option, so the split stays
    even even when some people are barred from some options.
    """
    load: dict[str, int] = {cid: 0 for cid, _ in options}
    out: list[str | None] = []
    for tried in people_tried:
        allowed = [cid for cid, token in options if not token or token not in tried]
        if not allowed:
            out.append(None)
            continue
        pick = min(allowed, key=lambda cid: load[cid])
        load[pick] += 1
        out.append(pick)
    return out


# ──────────────────────────────────────────────────────────────── compensation
#
# 2026-09-15 defect, proven live in `tools/ingest/runs/2026-09-15-cohort-go
# .json`: `_enroll_and_push` writes the `campaign_enrollments` row FIRST,
# then pushes to the provider — load-bearing order (`context/process/
# 10-smartlead-migration.md` row 18), never to be reordered. When the push
# then fails for every person at an account, the enrollment row and the
# account's apparent state both stay behind as if a real send happened: 55
# leads reached push that day, 0 passed, and 22 of 25 pinned cohort
# accounts looked busy the next day though nothing was ever sent. The fix
# is compensation in the SAME run, not reordering: close the enrollment as
# never-sent and put the account's state back the way this run found it —
# never for someone else's already-successful send.

# The `campaign_enrollments.outcome` value that means "this row was created
# but the sequence never actually started". `Never sent` was added to the
# closed select on 2026-09-16 (create-only `schema apply`, see schema.py)
# precisely for this case: unlike Completed/Bounced/Unsubscribed/Replied/
# Meeting booked it claims no send, reply or bounce ever happened, and
# unlike `Paused` it is not read as "still in campaign" by screen.py, so the
# person is free to be enrolled again. enrollment_repair.py writes the same
# value when it cleans up after a failed push.
PUSH_FAILED_ENROLLMENT_OUTCOME = "Never sent"


class PushFailed(RuntimeError):
    """Raised by `_enroll_and_push` when the enrollment row was written but
    the provider push itself then failed — the exact moment compensation is
    needed. Carries what `execute`'s rollback pass needs without a second
    Attio read: the new enrollment row's own id (`None` on a dry run, since
    `attio.create` never actually created one) and the person's company id.
    `execute` still stops the row `push:failed` on this, unchanged — this
    exception only ADDS the compensation, it never replaces the original
    reason.
    """

    def __init__(self, original: Exception, enrollment_id: str | None,
                 company_id: str | None) -> None:
        super().__init__(str(original))
        self.original = original
        self.enrollment_id = enrollment_id
        self.company_id = company_id


class PushHeld(RuntimeError):
    """Raised by `_enroll_and_push` when the enrollment row was written but
    the engine's own submission outcome is UNKNOWN (review F8, round two
    F5) — a timeout, a 5xx, a dropped connection, an unrecognised 422 code
    — anything `tools.linkedin.engine_client.EngineUnknown` carries, NEVER
    a definite rejection (`EngineRejected`/`EngineConflict`/
    `EngineAuthError`, which still raise `PushFailed` exactly as before
    this class existed). Carries `(original, enrollment_id, company_id,
    order_key)`; `execute`'s push loop stops the row `push:held_unknown`
    and appends NOTHING to `pending_rollbacks` — this is review F8 in one
    place: only a DEFINITE rejection may roll an enrollment back to
    `'Never sent'`. A lost HTTP response after a committed enrollment would
    otherwise leave an active engine order represented as never enrolled,
    which could release cross-channel exclusion for that person. Resolved
    later by retrying the same deterministic `orderKey`, or reading
    `GET /orders/{orderKey}` — never by this package guessing.
    """

    def __init__(self, original: Exception, enrollment_id: str | None,
                 company_id: str | None, order_key: str | None = None) -> None:
        super().__init__(str(original))
        self.original = original
        self.enrollment_id = enrollment_id
        self.company_id = company_id
        self.order_key = order_key


class ReadbackPaused(RuntimeError):
    """Raised by `_enroll_and_push` after a per-lead push whose read-back
    (`sales_send.readback_lead`, right after `add_lead`) found Smartlead's
    text differs from the approved text: the lead WAS pushed and enrolled,
    and is now paused before its send, its enrollment outcome `Paused`
    (ruled 2026-10-26). `field` names the first field that differs
    ('unreadable' when the lead could not be read twice: fail closed)."""

    def __init__(self, field: str, note: str = "") -> None:
        super().__init__(f"read-back mismatch on {field}{': ' + note if note else ''}")
        self.field = field
        self.note = note


class ReadbackPauseFailed(RuntimeError):
    """The read-back found a mismatch and the pause could not be made (the
    fence refused the campaign, or `pause_lead` failed). The lead is live in
    Smartlead with text Luka did not approve: dispatch prints a `!!!` line,
    pushes no further per-lead lead and exits non-zero."""

    def __init__(self, field: str, why: str) -> None:
        super().__init__(f"read-back mismatch on {field} and the pause failed: {why}")
        self.field = field
        self.why = why


# reply_agent.lane_of's rule (the first `/` segment of the campaign name
# that is a lane), copied: dispatch never imports the reply agent. Used only
# for the report's `pushed_by_lane` (F23.6).
LANES = ("sales", "podcast", "mentorship", "content")
LANE_ALIASES = {"referral": "sales", "dev-referral": "sales"}


def _lane_of(campaign_name) -> str | None:
    for part in str(campaign_name or "").split("/"):
        token = part.strip().lower()
        if token in LANES:
            return token
        if token in LANE_ALIASES:
            return LANE_ALIASES[token]
    return None


# ──────────────────────────────────────────────────────────────────── the work

def _report_silent_failures(report: dict) -> None:
    """An --apply run that "succeeded" but sent less than it routed, or left
    an enrollment it could not close (2026-10-24, Better Stack #bugs). A dry
    run, or a run where everyone was held or already enrolled, is normal."""
    if not report.get("applied"):
        return
    routed, pushed = report.get("routed", 0), report.get("pushed", 0)
    ctx = {"provider": report.get("provider"), "routed": routed, "pushed": pushed}
    if routed and pushed < routed:
        # e.g. no Smartlead key: add_lead skips the push yet says True, so
        # enrollments are written for emails that never go out.
        observe.problem("dispatch: routed leads never reached the sending provider",
                        tool="ingest.dispatch", **ctx)
    if report.get("failures"):
        observe.problem("dispatch: pushes failed", tool="ingest.dispatch",
                        failures=len(report["failures"]), first=str(report["failures"][0])[:300], **ctx)
    rollback_failures = (report.get("rollbacks") or {}).get("failures") or []
    if rollback_failures:
        observe.problem("dispatch: a failed push left an enrollment it could not close",
                        tool="ingest.dispatch", failures=len(rollback_failures),
                        first=str(rollback_failures[0])[:300], **ctx)


class Dispatcher:
    def __init__(self, attio: Attio, provider=None, icp: dict | None = None, *,
                 instantly=None, linkedin_provider=None) -> None:
        self.attio = attio
        # `provider` is the second positional slot (still a client object, as
        # every caller today passes one); `instantly=` is the deprecated
        # keyword alias kept for one wave (WP10 package scope). Neither
        # `provider` nor `instantly=` is given by any caller in this repo
        # today (every one of them constructs its own client and passes it
        # explicitly) — but when both ARE omitted, the fallback goes through
        # `sending_provider.get()`, the same `SENDING_PROVIDER`-reading
        # factory every other entry point uses, rather than hardcoding
        # `Instantly` here too: a `Dispatcher()` built with no provider must
        # obey the same switch as one built explicitly through the factory,
        # never default to Instantly regardless of `.env`.
        self.provider = provider if provider is not None else (
            instantly if instantly is not None else
            sending_provider.get(dry_run=attio.dry_run))
        self.instantly = self.provider    # deprecated alias attribute, one wave
        # The ICP the lead gate judges against. None means `icp.json` is read
        # at execute time (the "ICP changed" lever); tests inject their own.
        self.icp = icp
        self._list_id: str | None = None
        # WPL2 (2026-09-16): the second provider, the LinkedIn engine
        # (`LINKEDIN_PROVIDER`, "unipile"), for whichever campaign ids
        # `routing["channels"]` marks "LinkedIn". `None` until either a
        # caller injects one (every test double does, and an injected
        # provider is never overwritten) or `_ensure_linkedin_provider`
        # builds one lazily — the first time `execute()` actually sees a
        # LinkedIn campaign id in a routing table, never on construction.
        # An all-email run's Dispatcher never touches this attribute again
        # after `__init__`, so it never needs the engine's configuration in
        # the environment at all.
        self.linkedin_provider = linkedin_provider
        # `routing["channels"]` for the CURRENT `execute()` call, read by
        # `channel_for`/`provider_for`. Set fresh at the top of every
        # `execute()`, never carried over between calls on the same
        # instance — `{}` (the pre-`execute()` default) means every cid
        # answers "Email", the same default `channel_for` itself applies.
        self._channels: dict[str, str] = {}
        # Lazily loaded, once, the first time `_ensure_linkedin_provider`
        # actually builds the LinkedIn provider — never on construction.
        # The engine stores no copy text of its own (see
        # `unipile_provider._attach_copy`'s docstring), so this parsed copy
        # doc is where its step bodies come from.
        self._li_copy_specs: dict | None = None
        # The per-push read-back's one retry waits here (a test seam: the
        # tests swap in a no-op so a lead "not yet visible" costs no time).
        self.sleep = time.sleep

    # ---------------------------------------------------------------- reading

    def _queue_list_id(self) -> str | None:
        if self._list_id:
            return self._list_id
        for lst in self.attio._request("GET", "/lists")["data"]:
            if lst.get("api_slug") == LIST_SLUG:
                self._list_id = lst["id"]["list_id"]
                return self._list_id
        return None

    # ------------------------------------------------------- WPL2: channels

    def channel_for(self, cid: str) -> str:
        """Which channel `cid` was routed under THIS run, from the routing
        table's own `channels` map (`self._channels`, set at the top of
        `execute` from `routing_channels(routing)`). Defaults to `'Email'`
        — the one rule every reserved-key reader in this module shares — so
        a routing.json with no `channels` key routes every campaign through
        the email provider exactly as it did before WPL2."""
        return self._channels.get(cid, "Email")

    def _ensure_linkedin_provider(self):
        """Builds `self.linkedin_provider` the first time it is actually
        needed — the first cid `execute()` finds under `channel_for(cid) ==
        'LinkedIn'` — never on construction. An all-email run calls this
        zero times, so it never needs `ENGINE_URL` or any other engine
        setting in the environment. A caller-injected provider (every test
        double, and any real caller that wants to reuse one across calls)
        is never overwritten.

        Always `LINKEDIN_PROVIDER` ("unipile", the LinkedIn engine), built
        with the parsed LinkedIn copy doc (`linkedin_copy=`).
        `SENDING_PROVIDER` is NEVER consulted here — that env var selects
        the EMAIL provider only.
        """
        if self.linkedin_provider is None:
            self.linkedin_provider = sending_provider.get(
                name=LINKEDIN_PROVIDER, dry_run=self.attio.dry_run,
                linkedin_copy=self._linkedin_copy_specs())
        return self.linkedin_provider

    def _linkedin_copy_specs(self) -> dict:
        """The approved LinkedIn copy doc, parsed once per `Dispatcher` and
        cached — the LinkedIn engine's own campaign doc stores no body text
        at all (`unipile_provider._attach_copy`'s docstring), so this is
        the ONLY source `UnipileProvider.campaigns()`/`campaign()` have for
        a step's rendered words (review finding, WPU9: before this wiring
        existed every Unipile order shipped empty invitation notes and
        empty messages). Parsed with the LENIENT parser
        (`copy_doc.parse_linkedin_lenient`) — a doc that fails to parse (or
        is missing entirely) degrades to `{}` here, which
        `UnipileProvider`/`_attach_copy` already treat as "no copy source
        wired": every step's `variants` stays exactly as the engine alone
        built them, never a crash of the whole dispatch run over a
        copy-doc problem this function did not cause."""
        if self._li_copy_specs is None:
            try:
                from . import copy_doc
                specs, _errors = copy_doc.parse_linkedin_lenient()
            except Exception:      # noqa: BLE001 — any doc/file problem
                # degrades to "no copy source", never crashes the run.
                specs = {}
            self._li_copy_specs = specs
        return self._li_copy_specs

    def provider_for(self, cid: str):
        """The provider object that owns `cid` THIS run: the lazily-built
        `self.linkedin_provider` for a LinkedIn-channel campaign,
        `self.provider` (the email provider, unchanged) for anything else —
        including every cid absent from `routing["channels"]`, per
        `channel_for`'s own default."""
        if self.channel_for(cid) == "LinkedIn":
            return self._ensure_linkedin_provider()
        return self.provider

    def sweep(self, progress=None, ledger=None) -> list[Queued]:
        """Everyone currently on the Campaign queue list.

        Returns empty rather than raising when the list doesn't exist — that is
        the state of a workspace where ingest has never staged anyone, and it
        is a report, not a crash.

        `ledger` is the `dispatch` ledger stage, optional so `prepare()` and
        every other caller stays untouched. When given, every queue entry
        *arrives* here — a queue entry is the unit that can vanish, not the
        person — and an entry pointing at a deleted record is decided right
        here (`dispatch:ghost_entry`), since nothing downstream ever sees it.
        `execute()` decides everyone who does come back.
        """
        entry_by_person = self._queue_entries(progress)
        if entry_by_person is None:
            return []
        if ledger is not None:
            ledger.arrive(list(entry_by_person.keys()))
        return self._load_queued(entry_by_person, progress, ledger=ledger)

    def _queue_entries(self, progress=None) -> dict[str, list[str]] | None:
        """{person record id: [their queue entry ids]}, in the list's own
        fetch order, one row per person holding ALL their entries (bug
        sweep #31). Entry rows only: no person or company is read here, so
        this costs one request per 500 entries (7 for the 3,498-entry queue
        of 2026-10-15). None when the queue list does not exist."""
        say = progress or (lambda m: None)
        list_id = self._queue_list_id()
        if not list_id:
            return None

        entries, offset = [], 0
        while True:
            page = self.attio._request(
                "POST", f"/lists/{list_id}/entries/query",
                {"limit": 500, "offset": offset},
            )["data"]
            entries.extend(page)
            if len(page) < 500:
                break
            offset += len(page)
        say(f"queue has {len(entries)} entries")

        entry_by_person: dict[str, list[str]] = {}
        for e in entries:
            if e.get("parent_record_id"):
                entry_by_person.setdefault(e["parent_record_id"], []).append(e["id"]["entry_id"])
        return entry_by_person

    def _load_queued(self, entry_by_person: dict[str, list[str]], progress=None,
                     ledger=None) -> list[Queued]:
        """The people of `entry_by_person` and their companies, read by id,
        as `Queued` rows in the same order. An entry whose person record is
        deleted stops `dispatch:ghost_entry` on `ledger` (when given) and is
        left out. `ledger` must already have arrived these ids."""
        say = progress or (lambda m: None)
        # Read the queued people and their companies by id, in batches. The
        # reads scale with the queue, never with the CRM (a full walk over
        # 38k people to pick out 3k was ~10 minutes of rate-limited paging).
        say(f"loading {len(entry_by_person)} queued people")
        people = self.attio.by_ids(PEOPLE, entry_by_person)
        company_ids = set()
        for p in people.values():
            ref = (p.get("values") or {}).get("company") or []
            if ref:
                company_ids.add(ref[0].get("target_record_id"))
        say(f"loading {len(company_ids)} companies")
        companies = self.attio.by_ids("companies", company_ids)

        out = []
        for pid, entry_ids in entry_by_person.items():
            person = people.get(pid)
            if person is None:
                if ledger is not None:
                    ledger.stop(pid, "dispatch:ghost_entry")
                continue          # entry points at a deleted record
            ref = (person.get("values") or {}).get("company") or []
            company = companies.get(ref[0].get("target_record_id")) if ref else None
            out.append(Queued(person=person, company=company, entry_id=entry_ids[-1],
                              entry_ids=tuple(entry_ids)))
        return out

    def _history(self, wanted: set[str], progress=None) -> dict[str, dict]:
        """Enrollment history for the queued people: per person, the use-case
        tokens tried and the exact campaign ids entered. This is the re-touch
        memory — the CRM already holds it, so the agent doesn't have to."""
        say = progress or (lambda m: None)
        out: dict[str, dict] = {pid: {"tokens": set(), "campaign_ids": set(), "magnets": set()}
                                for pid in wanted}
        if not wanted:
            # Nobody to annotate, nothing to read: the empty case returns
            # in milliseconds, not after a needless request.
            return out
        # Filtered server-side on the person reference, batched by id, so the
        # read is sized by the routed people (not the 37k rows in the object).
        say(f"reading enrollment history for {len(wanted)} people")
        # Provider-neutral read (WP15), now per-ROW rather than per-run
        # (WPL2, 2026-09-16): a single run can push through TWO providers at
        # once, so "the current provider's own id column" is no longer one
        # answer for the whole run — it is a fact of the enrollment ROW
        # itself, read off the `provider` field THIS row was written with
        # (`_enroll_and_push` always sets it). A legacy row written before
        # that field existed carries no `provider` value at all; falling
        # back to `self.provider`'s own name there reproduces the exact
        # pre-WPL2 behaviour for every enrollment on record today. Only the
        # `campaign_ids` half of this is provider-specific — `use_case_token
        # (campaign_name)` below is UNCHANGED and provider-blind: the
        # re-touch rule reads the campaign NAME, which is what actually
        # carries history across a provider migration (or a channel).
        default_provider = getattr(self.provider, "name", "instantly")
        for row in self.attio.referencing(ENROLLMENTS, "person", wanted):
            ref = (row.get("values") or {}).get("person") or []
            pid = ref[0].get("target_record_id") if ref else None
            if pid not in out:
                continue
            if Attio.value(row, "outcome") == NEVER_SENT_OUTCOME:
                # Sales hook x magnet (F15.14): a row closed as never sent
                # (a rolled-back push, an unpush) claims no send. It blocks
                # no campaign, no use case and no magnet, the rule fill and
                # account_state already apply; Smartlead's own duplicate
                # refusal stays the safety net for an ambiguous push.
                continue
            magnet = sales_send.enrollment_magnet(row)
            if magnet:
                out[pid]["magnets"].add(magnet)
            token = use_case_token(Attio.value(row, "campaign_name"))
            if token:
                out[pid]["tokens"].add(token)
            row_provider = Attio.value(row, "provider") or default_provider
            try:
                id_slug = enrollment_id_slug(row_provider)
            except ValueError:
                # An enrollment row carrying a `provider` value this map
                # doesn't know (a retired provider's history, a future
                # provider, or a typo) cannot be read for its
                # campaign id — never a crash over one row's bookkeeping;
                # its use-case token above is unaffected.
                continue
            if id_slug is None:
                # A provider that writes no provider-id column (`unipile`:
                # the enrollment's campaign_name is its identity) has no
                # campaign id to record; its use-case token above still
                # counts.
                continue
            cid = Attio.value(row, id_slug)
            if cid:
                out[pid]["campaign_ids"].add(cid)
        return out

    # ---------------------------------------------------------------- prepare

    def prepare(self, progress=None) -> dict:
        """The payload the Hive agent receives. Facts and counts, never a
        recommendation. ~2,000 queued people collapse to a few dozen segment
        cards — the agent routes segments, it never reads leads."""
        queued = self.sweep(progress)
        groups: dict[str, Segment] = {}
        waiting_linkedin = unreachable = 0

        for q in queued:
            if not _email_ok(q.person):
                # The segment cards are email-routable people only.
                # LinkedIn-only people are not failures — they wait for the
                # LinkedIn channel and are counted so the report shows what
                # that channel would unlock.
                if Attio.value(q.person, "linkedin"):
                    waiting_linkedin += 1
                else:
                    unreachable += 1
                continue
            key, facts = segment_key(q.person, q.company)
            seg = groups.get(key)
            if seg is None:
                seg = groups[key] = Segment(key=key, facts=facts)
            seg.people.append(q)

        segments = sorted(groups.values(), key=lambda s: -s.size)
        return {
            "queue_list": LIST_NAME,
            "queued": len(queued),
            "routable_email": sum(s.size for s in segments),
            "waiting_for_linkedin": waiting_linkedin,
            "unreachable_no_channel": unreachable,
            "segments": [
                {"key": s.key, "count": s.size, **s.facts,
                 "sample_titles": _sample_titles(s),
                 "variable_coverage": _coverage(s)}
                for s in segments
            ],
        }

    # ---------------------------------------------------------------- execute

    def execute(self, routing: dict[str, list[str]], progress=None, *,
                label: str = "dispatch", write_run_report: bool = True,
                report_dir: str | None = None,
                planner_run: str | None = None,
                max_push: int | None = None,
                scope: str = "batch",
                batch: str | None = None,
                rendered_ids=None) -> dict:
        """Take the agent's routing table and make it real.

        Order per person is load-bearing: enrollment row FIRST, then the
        Instantly push, then the queue entry removal. A push with no enrollment
        row is invisible to screening — the person gets contacted again by the
        next batch. A row with no push errs the safe way and shows in the
        report. A surviving queue entry self-heals: tomorrow's execute sees the
        enrollment and just completes the removal.

        Pre-flight runs first, dry run and apply alike (`preflight.py`): a
        campaign that fails a check receives nobody, a lead that fails is held.
        Dry run differs from apply only in the writes.

        Four ledger stages, in the order a person moves through them:
        `dispatch` (every queue entry) -> `route` (segment has a live
        campaign or not) -> `preflight` (the per-lead judge) -> `push` (the
        actual enroll-and-send). This is a second, itemised view of the exact
        same decisions the counters above already make — nothing here changes
        who goes, only what gets written down about it. `execute` never
        raises `LedgerError`: a Lambda calls this, and a bug in the
        bookkeeping must never take down a real push. Every ledger call is
        routed through `_ledger_safe`, which swallows `LedgerError` and lets
        the resulting imbalance show up in the report instead of a traceback.

        **The batch allowlist** (`routing["people"]`, 2026-09-15). Routing is
        by SEGMENT, but the population is the whole Campaign queue, so a
        25-account batch routed every queued person who happened to share a
        segment key with one of its picks — 791 people on the day this was
        found, against decisions.md's "batches of 25 accounts, no more". When
        the routing carries `people`, this run is bounded to exactly those
        Attio person record ids: everyone else in the queue still ARRIVES at
        the `dispatch` stage and stops `dispatch:not_in_batch`, so the ledger
        balances and the report says how many were left for later batches.
        Nobody is ever enqueued here — a pick on the allowlist that is not in
        the queue is reported under `picks_not_in_queue` (the dispatch-side
        truth behind the planner's own `fill:not_in_queue` flag), never
        added. Without `people` nothing changes: a hand-written routing
        table sweeps the queue exactly as before.

        **`scope`** (speed-up 2026-10-16, `--scope batch|queue`). `"batch"`
        (the default) reads the queue's ENTRY rows as before, but loads only
        the allowlisted people and their companies: the rest of the queue
        still arrives and stops `dispatch:not_in_batch`, decided off the
        entry rows alone, never read (on 2026-10-15 every run loaded all
        3,498 queued people for a batch of about 50, 90-100 s a run).
        Routes, holds and pushes are the same as the full read; the one
        report difference is that a deleted record queued for ANOTHER batch
        counts as `not_in_batch` rather than `ghost_entry`, since it is
        never read. `"queue"` is the full read (people and companies of the
        whole queue), today's behaviour and the off switch. A routing with
        no `people` key has no batch to scope to and always reads the whole
        queue.

        `planner_run`, when given, calls `planner_writeback` once execute has
        finished — see that function's docstring. It never changes anything
        about the push itself; it is purely what happens to the numbers
        afterward.

        **`max_push`** (decisions.md 2026-09-16, "Pilot plan"): a cap on how
        many people actually reach the push stage THIS run — not a cap on
        who is routable, and not a gate. Everyone who would otherwise arrive
        at `push` (passed `dispatch`/`route`/`preflight`, not already
        dequeued or held) still arrives; only the first `max_push` of them,
        in a deterministic order, go on to `_enroll_and_push`. Every further
        one stops `dispatch:pilot_cap` right there — nothing is written to
        Attio for them, their queue entry is never removed, and their
        enrollment history is untouched, so the next run (no cap, or a
        larger one) picks them up exactly where this one left them. `None`
        (the default) means no cap, unchanged from before this existed.

        **Order** — the first N by:
          1. the routing file's own top-level `"people"` list order, when
             the batch allowlist is in use (`people_order(routing)`): the
             planner's own pick order, already load-bearing for identity via
             `routing_people`; or
          2. `sweep()`'s own return order (the Attio list-entries fetch
             order) when the routing carries no `people` key and there is
             therefore no routing-file order to fall back to.
        Ranked once, over the WHOLE run's push candidates — never per
        segment, since segments are visited largest-first (an unrelated
        tie-break) and the cap is a property of the run, not of which
        segment happens to be walked first.

        **Researched facts and review** (R4/R7,
        `context/process/16-research-driven-allocation.md`, decisions.md
        2026-10-05 "send_vars"). An Email pick's variables come from the
        person's `send_vars` written for its campaign (`send_vars_for`),
        never from the routing file. A pick whose copy uses a per-pick
        variable (`uses_pick_vars`) pushes only when `review.push_hold`
        lets it: `send_vars` written for this campaign and unexpired,
        `hook_status` approved, and dispatch's own render equal to the
        stored `review_email`. Otherwise it stops `push:review_pending`,
        `push:review_rejected` or `push:fact_expired`, before the enrollment
        write. Copy without a per-pick variable (hook copy included) pushes
        exactly as before.

        **The per-lead path** (sales hook x magnet, 2026-10-26). A campaign
        whose copy carries the per-lead variables (`preflight` judges
        `per_lead_copy`) is sent the approved `review_email`, split into
        subject and body, plus emails 2-3 from `send_vars`: exactly 4 lead
        variables (`lead_payload(..., per_lead=True)`). `batch` is the
        dispatch's batch label; `rendered_ids` (default: read once from
        `report.newest('review', batch)`) is everyone that batch's review
        render passed. The gate is `sales_send.per_lead_hold`, never
        `review.push_hold`: approved emails never expire, a stale draft
        never sends, a held colleague never blocks an approved one, the
        same magnet never goes to a person twice. The enrollment carries
        `hook_id`, `magnet_id` and `config_version`. Each push is read back
        at once and a mismatch pauses only that lead (`ReadbackPaused`); a
        failed pause halts further per-lead pushes (`ReadbackPauseFailed`).
        Any Email push into one of the 5 retired sales campaigns is held
        `push:campaign_retired`, approved or not.
        """
        from . import preflight          # preflight imports this module; no cycle at load
        from . import review             # review imports this module too
        say = progress or (lambda m: None)
        if scope not in SCOPES:
            raise ValueError(f"scope must be one of {', '.join(SCOPES)}, got {scope!r}")
        # The batch LABEL, kept apart: `batch` is reused below for the
        # (segment, person) list this run judges.
        batch_label = batch
        started = now_iso()
        led = Ledger("ingest", vocabulary=REASONS, flag_vocabulary=FLAGS)
        dispatch_stage = led.stage("dispatch")
        route_stage = led.stage("route", input="dispatch")

        def _ledger_safe(fn, *a, **kw) -> None:
            try:
                fn(*a, **kw)
            except LedgerError as e:
                say(f"ledger bookkeeping bug (never fatal): {e}")

        def _finish(rep: dict) -> dict:
            # THE FIX (2026-09-16): the ledger — `stages` (and `ledger`, the
            # older name test_ingest.py already reads — same list, same
            # shape, `Stage.to_dict()`), `balanced`, `unbalanced`,
            # `ledger_rendered` — is attached to `rep` FIRST, before
            # `planner_writeback` is ever called. Before this fix, the call
            # order was reversed: `planner_writeback(planner_run, rep, ...)`
            # ran, and only afterward did `rep['ledger']` (and friends) get
            # set. `pushed`/`by_campaign`/`needs_activation`/
            # `picks_not_in_queue` were already on `rep` by the time
            # `_finish` runs either way — those are set earlier in
            # `execute` — but the per-stage id detail was not, so on the
            # live `--apply --planner-run` hot path the planner's own
            # `tools.planner.writeback.went_ids` always got a report with NO
            # `stages` key at all: only the top-level counters, never a
            # positive, itemised account of who actually reached `push`.
            # `went_ids` now defends itself against that shape regardless
            # (`tools/planner/CLAUDE.md`), but dispatch should hand over the
            # finished report, not force the planner to guess around a
            # half-built one.
            #
            # These are computed straight off `led` (the same object
            # `build_report`/`write_report` will read again just below) —
            # not by calling `build_report` here — because `build_report`
            # needs `extra`, and `extra` itself needs to carry this call's
            # own `planner_writeback` result. Computing it twice is
            # redundant but not wrong: nothing about `led` mutates between
            # the two reads, so both computations agree.
            stages = led.to_dict()
            ledger_unbalanced: list[str] = []
            for stg in led._stages.values():
                try:
                    stg.balance()
                except LedgerError as e:
                    ledger_unbalanced.append(str(e))
            rep["ledger"] = stages
            rep["stages"] = stages
            rep["balanced"] = not ledger_unbalanced
            rep["unbalanced"] = ledger_unbalanced
            rep["ledger_rendered"] = led.render()

            # Planner write-back happens here, immediately before the report
            # is persisted, so the file on disk and the dict this returns
            # always agree on what was called — and the planner now sees the
            # complete, finished report (ledger included), never a
            # half-built one. The early "no campaign passed pre-flight"
            # return never reaches this at all — its own literal
            # {"called": False, ...} is set at the return site instead.
            if "planner_writeback" in rep:
                pass          # the early short-circuit already set its own literal
            elif planner_run:
                rep["planner_writeback"] = planner_writeback(
                    planner_run, rep, attio=self.attio, apply=not self.attio.dry_run)
            else:
                rep["planner_writeback"] = None
            # WP10: `already_in_campaign` is the same fact as
            # `already_in_instantly` under the provider-neutral name — one
            # wave, both spellings, one value. `tools/planner/loop.py` reads
            # either. Set on the returned dict here, before `extra` (below)
            # carries both into the persisted file too.
            rep["already_in_campaign"] = rep.get("already_in_instantly", 0)
            # Contract C2 (speed-up 2026-10-16): the 429s each provider
            # retried and got through, and the lowest rate-limit headroom
            # it was told about, per provider name. A provider that keeps
            # no such count (every test double, the LinkedIn engine today)
            # is simply absent: absent = 0 / not measured.
            throttled: dict[str, int] = {}
            rl_min: dict[str, int] = {}
            for p in (self.provider, self.linkedin_provider):
                pname = getattr(p, "name", None) if p is not None else None
                if not isinstance(pname, str):
                    continue
                n = getattr(p, "throttled", None)
                if isinstance(n, int) and not isinstance(n, bool):
                    throttled[pname] = throttled.get(pname, 0) + n
                m = getattr(p, "ratelimit_min_remaining", None)
                if isinstance(m, int) and not isinstance(m, bool):
                    rl_min[pname] = min(m, rl_min.get(pname, m))
            rep["throttled"] = throttled
            rep["ratelimit_min_remaining"] = rl_min
            ended = now_iso()
            cost = {"instantly_pushes": rep.get("pushed", 0)}
            pf = rep.get("preflight") or {}
            extra = {
                "provider": rep.get("provider"),
                "routed": rep.get("routed", 0), "pushed": rep.get("pushed", 0),
                "exhausted_use_cases": rep.get("exhausted_use_cases", 0),
                "already_enrolled": rep.get("already_enrolled", 0),
                "unrouted_people": rep.get("unrouted_people", 0),
                "held_missing_variables": rep.get("held_missing_variables", 0),
                "held_preflight": rep.get("held_preflight", 0),
                "held_fact_expired": rep.get("held_fact_expired", 0),
                "held_review": rep.get("held_review", 0),
                # Sales hook x magnet (F23.10): the per-lead facts every
                # reader (readback, approve_drafts, open_ids, the activate
                # and canary guards, the Cursor gate) reads under `report`.
                "batch": rep.get("batch"),
                "held_per_lead_invalid": rep.get("held_per_lead_invalid", 0),
                "held_magnet_repeat": rep.get("held_magnet_repeat", 0),
                "held_per_lead_stale": rep.get("held_per_lead_stale", 0),
                "held_campaign_retired": rep.get("held_campaign_retired", 0),
                "per_lead": rep.get("per_lead"),
                "pushed_by_lane": rep.get("pushed_by_lane", {}),
                "already_in_instantly": rep.get("already_in_instantly", 0),
                "already_in_campaign": rep.get("already_in_campaign", 0),
                # The 25-account rule's three numbers, on disk for the same
                # reason `preflight` and `needs_activation` are: "how much of
                # the queue did this batch leave alone, and which of its own
                # picks never made it to the queue" must be answerable from
                # tools/ingest/runs/<date>-<label>.json, not from scrollback.
                "batch_people": rep.get("batch_people"),
                "not_in_batch": rep.get("not_in_batch", 0),
                "picks_not_in_queue": rep.get("picks_not_in_queue", []),
                # Speed-up 2026-10-16: which read this run made (`scope`,
                # C3) and the two vendor-pressure facts (C2), so a canary
                # can prove from the file alone that nothing was throttled.
                "scope": rep.get("scope"),
                "throttled": rep.get("throttled", {}),
                "ratelimit_min_remaining": rep.get("ratelimit_min_remaining", {}),
                # decisions.md 2026-09-16 "Pilot plan": the cap this run was
                # given (or None) and how many otherwise-routable people it
                # held back — on disk for the same reason `needs_activation`
                # is, so "was this the pilot, and who got capped" survives
                # past terminal scrollback.
                "max_push": rep.get("max_push"),
                "capped": rep.get("capped", 0),
                "lead_cap": pf.get("lead_cap"),
                "capacity": pf.get("capacity"),
                # The whole pre-flight verdict, campaigns included, rides into
                # the persisted file (2026-09-15): the printed report carried
                # `preflight.campaigns` but the file on disk only ever kept
                # `lead_cap`/`capacity`, so "which campaign failed and why"
                # died with the terminal scrollback and the only way to answer
                # it later was a three-minute re-run. `lead_cap`/`capacity`
                # stay where they are — anything already reading them keeps
                # working.
                "preflight": pf,
                "planner_writeback": rep.get("planner_writeback"),
                # Same reasoning as `preflight` just above: without this the
                # go step's activation list would only ever exist in
                # terminal scrollback, never survive to
                # `tools/ingest/runs/<date>-<label>.json`.
                "needs_activation": rep.get("needs_activation", []),
                # WPL2 (2026-09-16): any cid the routing's `channels` map
                # disagreed with itself about (see the field's own comment
                # on the `report` skeleton below) — on disk for the same
                # "must survive past scrollback" reason as `needs_activation`.
                "campaign_channel_conflicts": rep.get("campaign_channel_conflicts", {}),
                # WPU9: two separate numbers, never combined into one — see
                # the report skeleton's own comment for why. Persisted so
                # "how many enrollments this run created" and "how many
                # invitations actually went out" both survive past
                # scrollback, the same "must survive past scrollback" rule
                # `needs_activation`/`preflight` above already follow.
                "enrollments_created": rep.get("enrollments_created", 0),
                "invitations_sent": rep.get("invitations_sent", 0),
                "invitations_sent_note": rep.get("invitations_sent_note"),
                "suppression_push": rep.get("suppression_push"),
            }
            kwargs = dict(tool="ingest", label=label, ledger=led, started=started,
                         ended=ended, cost=cost, applied=not self.attio.dry_run,
                         extra=extra)
            if write_run_report:
                path, built = write_report(directory=report_dir, **kwargs)
            else:
                path, built = None, build_report(**kwargs)
            # `built` recomputes the identical ledger facts already attached
            # to `rep` above (same `led`, nothing mutates it in between) —
            # reassigning from `built` here keeps the persisted file and the
            # returned dict provably in agreement rather than trusting two
            # independent computations to have matched.
            rep["ledger"] = built["stages"]
            rep["stages"] = built["stages"]
            rep["balanced"] = built["balanced"]
            rep["unbalanced"] = built["unbalanced"]
            rep["run_report"] = path
            rep["ledger_rendered"] = led.render()
            return rep

        plan = normalize_routing(routing)
        # None = unbounded (legacy hand-written routing); a set = this run is
        # the planner's batch and nothing outside it moves. See the docstring.
        allowlist = routing_people(routing)
        order = people_order(routing)
        if allowlist is not None:
            say(f"batch allowlist: {len(allowlist)} people from the plan's picks")

        # WPL2 (2026-09-16): the two channel maps for THIS run, read once,
        # up front — `self._channels` backs `channel_for`/`provider_for` for
        # the rest of this call. Both default to `{}` (every lookup answers
        # 'Email') when the routing carries neither key, so a routing.json
        # written before WPL2 behaves byte for byte as it always did.
        self._channels = routing_channels(routing)
        person_channels = routing_person_channels(routing)
        # 2026-10-05 integration pass: the planner's one campaign per pick.
        person_campaigns = routing_person_campaigns(routing)

        # Campaign gate: every id judged against ITS OWN channel's provider
        # once, up front, and before any Attio read. The judge carries
        # name/exists/token/has_bcc for the rest of execute; `ok` is the
        # strict superset of the old exists-and-has-bcc test (status,
        # delays, senders, copy on top).
        cids_all = list(dict.fromkeys(c for e in plan.values() for c in e["campaigns"] if c))
        email_cids = [c for c in cids_all if self.channel_for(c) != "LinkedIn"]
        li_cids = [c for c in cids_all if self.channel_for(c) == "LinkedIn"]

        # A cid the routing table's own `channels` map calls LinkedIn but
        # that ALSO turns out to be a real campaign on the email provider is
        # a tab defect (the Campaigns tab's column K/M holding the same
        # literal id for two different rows) — never silently pushed to the
        # wrong vendor. Checked only when there IS a LinkedIn cid to check
        # (an all-email run never makes this call, and never builds
        # `self.linkedin_provider`, at all) and only against the email
        # provider (never the reverse: checking every email cid against
        # the LinkedIn engine too would force-build the LinkedIn provider on
        # every run, exactly what an all-email run must never do).
        campaign_channel_conflicts: dict[str, str] = {}
        if li_cids:
            self._ensure_linkedin_provider()
            if self.provider.api_key:
                still_li = []
                for cid in li_cids:
                    try:
                        conflict = self.provider.campaign(cid) is not None
                    except Exception:
                        conflict = False
                    if conflict:
                        campaign_channel_conflicts[cid] = (
                            "routing declared this id LinkedIn, but it also exists "
                            "as a campaign on the email provider; treated as Email")
                        email_cids.append(cid)
                    else:
                        still_li.append(cid)
                li_cids = still_li
        email_cids = list(dict.fromkeys(email_cids))
        used_linkedin = bool(li_cids)

        campaigns = preflight.check_campaigns(self.provider, email_cids,
                                              strict=not self.attio.dry_run,
                                              channel="Email")
        if used_linkedin:
            campaigns.update(preflight.check_campaigns(
                self.linkedin_provider, li_cids,
                strict=not self.attio.dry_run, channel="LinkedIn"))

        # THE DEFECT FIX (2026-09-15, campaign-copy-review-2026-09-15.md): a
        # campaign's real Required set is its OWN routing entry's declared
        # `require` UNION whatever its copy references (`required_for`,
        # from `preflight.copy_required_vars` — already computed above when
        # the campaign was judged, no second Instantly fetch). A campaign
        # whose copy uses {{location}} while the tab names only `firstName`
        # used to satisfy the push guard perfectly while rendering a hole;
        # the copy is now the source of truth for what a lead needs. That
        # per-segment union is applied at the two places that judge a lead
        # against it (`cannot_go` below, and the push guard further down) —
        # `required_for` is what computes it, called fresh for each segment
        # so a campaign reused by several routing rows never inherits a
        # variable another row declared for itself.
        #
        # `required_from_copy`, written back onto each campaign's judged
        # dict (and therefore riding into `report.preflight.campaigns`), is
        # a REPORTING fact only — every copy variable that at least one
        # referencing routing row does not already declare — so the tab can
        # be corrected later without re-deriving it from a run report.
        required_from_copy_by_cid: dict[str, set[str]] = collections.defaultdict(set)
        for entry in plan.values():
            entry_require = set(entry["require"])
            for cid in entry["campaigns"]:
                copy_vars = set(campaigns.get(cid, {}).get("copy_required_vars") or [])
                required_from_copy_by_cid[cid].update(copy_vars - entry_require)
        for cid, camp in campaigns.items():
            camp["required_from_copy"] = sorted(required_from_copy_by_cid.get(cid, set()))

        unknown = sorted(cid for cid, c in campaigns.items() if not c["exists"])
        if unknown and self.provider.api_key:
            say(f"{len(unknown)} campaign ids not found in Instantly — their segments stay queued")
        missing_bcc = sorted(cid for cid, c in campaigns.items()
                             if c["exists"] and not c["has_bcc"])
        if missing_bcc and self.provider.api_key:
            say(f"{len(missing_bcc)} campaigns missing the {REQUIRED_BCC} BCC — refusing to push into them")
        live_plan = {key: [c for c in e["campaigns"] if c in campaigns and campaigns[c]["ok"]]
                     for key, e in plan.items()}
        bad = [c for c in cids_all if not campaigns[c]["ok"]]
        if bad and self.provider.api_key:
            say(f"{len(bad)} campaigns failed pre-flight: their segments stay queued")

        # Fleet capacity is a read, not a gate (decisions.md 2026-09-14):
        # computed once here so both the short-circuit report below and the
        # real one further down carry the same number. Always the EMAIL
        # provider's fleet — its shape is read elsewhere and must not move
        # (11-linkedin-heyreach.md §1, "pre-flight wiring").
        # `daily_send_capacity` counts only mailboxes on a live campaign
        # (2026-10-12); `all_healthy_capacity` keeps the old full sum.
        capacity = preflight.fleet_capacity(preflight.fetch_accounts(self.provider),
                                            preflight.fetch_live_senders(self.provider))

        def _preflight_report(verdict) -> dict:
            # `seats` (WPL2) rides in only when a LinkedIn campaign is
            # actually in play this run — an all-email run's report carries
            # exactly the shape it always did.
            if used_linkedin:
                return preflight.report(campaigns, verdict, capacity=capacity,
                                        seats=preflight.seat_report(self.linkedin_provider))
            return preflight.report(campaigns, verdict, capacity=capacity)

        report = {
            "applied": not self.attio.dry_run,
            # Duck-typed fakes built before the provider interface existed
            # (test doubles included) have no `.name` attribute — default to
            # 'instantly' rather than crash on one.
            "provider": getattr(self.provider, "name", "instantly"),
            "routed": 0, "pushed": 0, "exhausted_use_cases": 0,
            "already_enrolled": 0, "unrouted_people": 0,
            "by_campaign": {}, "unrouted_segments": [], "unknown_campaign_ids": unknown,
            "campaigns_missing_bcc": missing_bcc,
            "missing_variables": {}, "held_missing_variables": 0,
            "held_preflight": 0, "already_in_instantly": 0,
            # R4/R7 (2026-10-05): picks held at push because their
            # `send_vars` expired (`push:fact_expired`), or because their
            # personalized email is not approved as rendered
            # (`push:review_pending` / `push:review_rejected`).
            "held_fact_expired": 0, "held_review": 0,
            # Sales hook x magnet (2026-10-26): the per-lead path. `per_lead`
            # carries every per-lead send (with the ids the reply agent and
            # READBACK join on), every per-lead hold by code, the leads the
            # read-back paused and any pause that failed; `pushed_by_lane`
            # counts the routed pushes per lane (`li/<lane>` for LinkedIn).
            "batch": batch_label,
            "held_per_lead_invalid": 0, "held_magnet_repeat": 0,
            "held_per_lead_stale": 0, "held_campaign_retired": 0,
            "per_lead": {"campaigns": [], "review_report": None, "sends": [], "held": {},
                         "paused": [], "pause_failed": []},
            "pushed_by_lane": {},
            # The batch allowlist's two numbers. `batch_people` is None when
            # the routing carried no `people` key (unbounded, legacy);
            # `not_in_batch` counts the queue entries left for a later batch;
            # `picks_not_in_queue` names the allowlisted picks the sweep never
            # saw — dispatch enqueues nobody, so this is a report, not a fix.
            "batch_people": None if allowlist is None else len(allowlist),
            "not_in_batch": 0,
            "picks_not_in_queue": [],
            # The read this run makes: "batch" only when there is a batch
            # (`people`) to scope to, else the whole queue (see docstring).
            "scope": scope if allowlist is not None else "queue",
            "preflight": _preflight_report(None),
            "failures": [],
            # WPL2 (2026-09-16): any cid `routing["channels"]` called
            # LinkedIn that also exists as a real campaign on the email
            # provider — a Campaigns-tab defect (the same literal id used
            # for two different rows), never silently pushed to the wrong
            # vendor. Treated as Email for the rest of this run; see the
            # comment above where this is computed.
            "campaign_channel_conflicts": campaign_channel_conflicts,
            # Every Draft campaign that received (or, in a dry
            # run, would have received) at least one lead THIS run — the go
            # step's punch list for which campaigns to activate now that
            # they have leads. Empty here; the real loop below fills it in
            # right before `report["pushed"]` is computed.
            "needs_activation": [],
            # Compensation for a push that failed AFTER its enrollment row
            # was written (see the `PUSH_FAILED_ENROLLMENT_OUTCOME` comment
            # above `Dispatcher`). Empty here — nobody has failed yet on
            # this short-circuit path (no campaign passed pre-flight, so
            # nothing was ever enrolled) — the real loop fills it in below.
            "rollbacks": {"enrollments_closed": 0, "accounts_restored": 0, "failures": []},
            # decisions.md 2026-09-16 "Pilot plan": `max_push` is the cap
            # this run was given (or None — no cap), and `capped` is how many
            # otherwise-routable people were stopped `dispatch:pilot_cap`
            # rather than pushed. Set on the skeleton so both the short-
            # circuit path (no campaign passed pre-flight) and the real one
            # below report the same shape.
            "max_push": max_push,
            "capped": 0,
            # WPU9: two SEPARATE numbers, never added together and never
            # presented as one figure. `enrollments_created` is exactly
            # what `--max-push N` bounds — a successful `_enroll_and_push`
            # call, dry or apply. `invitations_sent` is a DIFFERENT fact —
            # how many actually went out the wire — read from
            # `provider.analytics()` when the provider exposes one, else 0
            # with `invitations_sent_note` saying why. Filled in for real
            # once the push loop runs; this skeleton value covers the
            # short-circuit path just below (no campaign passed
            # pre-flight — nobody was ever enrolled).
            "enrollments_created": 0,
            "invitations_sent": 0,
            "suppression_push": None,
        }
        # The per-lead campaigns this run, and who this batch's newest
        # applied review render passed (`rendered_ids`, read once). A
        # missing or partial report leaves nobody rendered: every per-lead
        # pick then holds push:per_lead_stale (dispatch.sh and main() refuse
        # that case before a dry run, F23.11).
        per_lead_cids = sorted(cid for cid, c in campaigns.items() if c.get("per_lead_copy"))
        report["per_lead"]["campaigns"] = per_lead_cids
        # (Not `rendered`: the LinkedIn push below reuses that name.)
        per_lead_rendered: set[str] = set()
        if per_lead_cids:
            if rendered_ids is not None:
                per_lead_rendered = set(rendered_ids)
            elif batch_label:
                rpath, rdoc, problem = sales_send.review_report(batch_label)
                report["per_lead"]["review_report"] = rpath
                if problem:
                    say(f"per-lead: {batch_label} review report {problem}; every per-lead pick is stale")
                else:
                    per_lead_rendered = sales_send.rendered_ids(rdoc)

        if not any(live_plan.values()):
            # Nothing can receive, so the QUEUE is not worth reading — the
            # size-aware read this module is built around. That read is what
            # this branch still avoids. But a bounded batch (`allowlist` is
            # not None) already names every id it was going to route, paid
            # for 87 lines earlier at `routing_people(routing)` — there is no
            # excuse for those ids to vanish with no reason. Review fix
            # (2026-09-16): each one now arrives and stops
            # `route:campaign_failed_preflight` here, exactly the code and
            # stage this same failure uses further down when it's found
            # per-segment instead of for the whole batch at once.
            report["note"] = "no campaign passed pre-flight; queue not read"
            report["preflight"]["leads"]["skipped"] = report["note"]
            if allowlist is not None:
                ids = sorted(allowlist)
                _ledger_safe(dispatch_stage.arrive, ids)
                for rid in ids:
                    _ledger_safe(dispatch_stage.pass_on, rid)
                _ledger_safe(route_stage.arrive, ids)
                detail = ", ".join(sorted(cids_all)) or "no campaigns routed"
                for rid in ids:
                    _ledger_safe(route_stage.stop, rid,
                                "route:campaign_failed_preflight", detail)
                # Per-segment people counts need the queue read this branch
                # exists to avoid — `unrouted_people` is the one number this
                # path can state honestly, `unrouted_segments` stays empty
                # (the default `report` shape) rather than a guess.
                report["unrouted_people"] = len(ids)
            # The planner has nothing to write back either — no campaign
            # means nobody went — and this branch never reaches the real
            # write-back call further down `_finish`, so its own literal
            # takes the place `_finish` would otherwise fill in.
            report["planner_writeback"] = {"called": False,
                                           "reason": "no campaign passed pre-flight"}
            return _finish(report)

        if scope == "batch" and allowlist is not None:
            # Batch scope: the queue's entry rows are read as always (every
            # entry still arrives at `dispatch`), but only the batch's own
            # people are loaded. Everyone else is decided right here off
            # their entry row, the same `dispatch:not_in_batch` stop the
            # full read gives them below, without reading their record.
            entry_by_person = self._queue_entries(say) or {}
            _ledger_safe(dispatch_stage.arrive, list(entry_by_person))
            for pid in entry_by_person:
                if pid not in allowlist:
                    report["not_in_batch"] += 1
                    _ledger_safe(dispatch_stage.stop, pid, "dispatch:not_in_batch")
            queued = self._load_queued(
                {pid: e for pid, e in entry_by_person.items() if pid in allowlist},
                say, ledger=dispatch_stage)
        else:
            queued = self.sweep(say, ledger=dispatch_stage)

        def in_batch(q: Queued) -> bool:
            return allowlist is None or q.record_id in allowlist

        if allowlist is not None:
            # Purely a report line: the allowlisted picks the sweep never
            # returned. Measured against what came back, so a ghost entry
            # (queued, but the person record is deleted) counts here too —
            # dispatch could not act on it either way. Never enqueued.
            report["picks_not_in_queue"] = sorted(
                allowlist - {q.record_id for q in queued})
            if report["picks_not_in_queue"]:
                say(f"{len(report['picks_not_in_queue'])} pick(s) on the allowlist "
                    f"are not in the queue; reported, never enqueued")

        # WPL2 (2026-09-16): per-person reachability is now a function of
        # THEIR assigned channel (`person_channels`, defaulting to 'Email'
        # exactly like `channel_for` does) — Email means `_email_ok`
        # unchanged, LinkedIn means a non-empty `linkedin` value. Used here
        # and again below for `segments`, so the two filters can never
        # disagree about who is reachable this run.
        def _reachable(person: dict, ch: str) -> bool:
            if ch == "LinkedIn":
                return bool(Attio.value(person, "linkedin"))
            return _email_ok(person)

        # Stage 1, `dispatch`: everyone `sweep` returned already arrived and
        # had its ghosts stopped; decide the rest of the swept people here —
        # the same filter `segments` below applies, now recorded per person.
        # Batch membership is decided FIRST: it is the coarser fact (this
        # person belongs to a later batch, whatever else is true of them),
        # and it is the 25-account rule, so it owns the whole stop.
        #
        # `dispatch:waiting_for_linkedin` and `dispatch:no_channel` keep
        # their EXACT pre-WPL2 meanings — a person the run cannot reach on
        # their OWN assigned channel who nonetheless carries a `linkedin`
        # value is `waiting_for_linkedin` (they may simply be assigned to
        # Email this run, or their run has no live LinkedIn campaign at
        # all — either way, LinkedIn is a real option for them later);
        # `no_channel` means neither reach exists at all.
        for q in queued:
            ch = person_channels.get(q.record_id, "Email")
            if not in_batch(q):
                report["not_in_batch"] += 1
                _ledger_safe(dispatch_stage.stop, q.record_id, "dispatch:not_in_batch")
            elif not _reachable(q.person, ch):
                if Attio.value(q.person, "linkedin"):
                    _ledger_safe(dispatch_stage.stop, q.record_id,
                                "dispatch:waiting_for_linkedin")
                else:
                    _ledger_safe(dispatch_stage.stop, q.record_id, "dispatch:no_channel")
            else:
                _ledger_safe(dispatch_stage.pass_on, q.record_id)
        if allowlist is not None:
            say(f"{report['not_in_batch']} queue entr(ies) left for a later batch")

        segments: dict[str, Segment] = {}
        rekeyed: list[tuple[str, str]] = []
        for q in queued:
            ch = person_channels.get(q.record_id, "Email")
            if not in_batch(q) or not _reachable(q.person, ch):
                continue
            key, facts = segment_key(q.person, q.company)
            pinned = person_campaigns.get(q.record_id)
            if key not in plan and pinned:
                # The planner pinned this person to exactly one campaign (C3),
                # but an attribute in the segment key (e.g. outreach_track)
                # changed after the plan was written: route them by their
                # pinned campaign through a segment entry that carries it,
                # never leave them unrouted (2026-10-06, e2e run).
                alt = next((k for k, e in plan.items() if pinned in e["campaigns"]), None)
                if alt is not None:
                    rekeyed.append((q.record_id, f"{key} -> {alt}"))
                    key = alt
            segments.setdefault(key, Segment(key=key, facts=facts)).people.append(q)

        # Stage 2, `route`: everyone who passed `dispatch` arrives here —
        # segments, not people, are what fail this stage, so every member of
        # a dead segment stops under the same code together.
        _ledger_safe(route_stage.arrive,
                    [q.record_id for seg in segments.values() for q in seg.people])
        for rid, detail in rekeyed:
            _ledger_safe(route_stage.flag, rid, "route:segment_rekeyed", detail)

        # Only the people a live campaign, on THEIR OWN channel, can
        # actually receive are looked at from here on: history and
        # pre-flight both scale with the routing, not with the queue. A
        # segment can legitimately hold both channels' people
        # (`segment.py`'s key carries no channel) — a person whose channel
        # has no live cid in this segment is excluded from `batch` here and
        # stopped at `route` below, in the SAME per-segment loop that used
        # to only ever check "does the segment have any live cid at all".
        batch = [(key, q) for key, seg in segments.items() if live_plan.get(key)
                 for q in seg.people
                 if narrow_to_person(
                     [c for c in live_plan[key]
                      if self.channel_for(c) == person_channels.get(q.record_id, "Email")],
                     q.record_id, person_campaigns)]
        history = self._history({q.record_id for _, q in batch}, say)

        # Lead gate: one batch, one membership question to Instantly. A lead
        # that fails stays queued and is reported; a lead Instantly already
        # holds in any campaign is dequeued, since nothing here could ever
        # push it (the same self-heal the enrollment check below does).
        # `blocked` tells the one-per-company rule which people the loop
        # below will drop anyway, so they never claim a company slot.
        # Per-segment Required sets, once per live segment key rather than
        # once per person: `required_for` is the tab's own `require` for
        # THIS routing row union what each live campaign's copy references
        # — see the comment above `required_from_copy_by_cid` for why this
        # must stay per (segment, campaign), never a global per-cid table.
        required_by_cid_by_key = {
            key: {cid: required_for(plan[key], cid, campaigns) for cid in cids}
            for key, cids in live_plan.items() if cids
        }

        leads = []
        for key, q in batch:
            # Per-person channel filter (WPL2, 2026-09-16): the segment's
            # live cids narrowed to just THIS person's own channel — the
            # whole reason `person_channel` exists (requirement #4: a
            # segment key carries no channel, so one segment can legitimately
            # hold both channels' people, and each must only ever be offered
            # THEIR channel's campaigns). `batch` above already guarantees
            # this list is non-empty for every entry here.
            ch = person_channels.get(q.record_id, "Email")
            cids = narrow_to_person([cid for cid in live_plan[key] if self.channel_for(cid) == ch],
                                    q.record_id, person_campaigns)
            options = [(cid, campaigns[cid]["token"]) for cid in cids]
            req = required_by_cid_by_key[key]
            # R4: the person's `send_vars` for their one campaign, so a pick
            # whose listing facts live there is not called blocked (none on
            # LinkedIn, or when the segment's even split leaves several ids).
            sv = (send_vars_for(q.person, campaigns[cids[0]]["name"] or cids[0])
                  if ch == "Email" and len(cids) == 1 else {})
            # Sales hook x magnet: a per-lead pick is judged by the push's own
            # gate (`per_lead_hold`) in place of `cannot_go`, so an unapproved,
            # stale or invalid person never takes a company slot from an
            # approved colleague; a pick into a retired campaign never goes.
            if ch == "Email" and cids and all(str(c) in sales_send.RETIRED_SALES_CAMPAIGNS
                                              for c in cids):
                blocked = "campaign_retired"
            elif ch == "Email" and len(cids) == 1 and campaigns[cids[0]].get("per_lead_copy"):
                hold = sales_send.per_lead_hold(
                    q.person, sv, campaigns[cids[0]]["name"] or cids[0],
                    sent_magnets=history[q.record_id]["magnets"], batch=batch_label,
                    rendered_ids=per_lead_rendered)
                blocked = hold[0] if hold else None
            else:
                blocked = cannot_go(q.person, q.company, history[q.record_id]["tokens"],
                                    options, req, send_vars=sv)
            # `Lead.campaign_codes`: the bare blocking codes EVERY live
            # option for this lead shares — `no_seat`/`sequence_missing`
            # from `judge_campaign`'s own `blocking_codes` — the same "only
            # when every option would hold them" rule `cannot_go` already
            # uses for exhausted use-cases and missing variables. A tuple,
            # matching `Lead.campaign_codes`'s own declared type.
            blocking_lists = [set(campaigns[c].get("blocking_codes") or []) for c in cids]
            campaign_codes = tuple(sorted(set.intersection(*blocking_lists))) if blocking_lists else ()

            # WPU9: the render-gate facts, for every LinkedIn lead (the
            # LinkedIn engine is the only LinkedIn provider). Review fix: a
            # segment's routing row CAN legally name more than one live
            # LinkedIn campaign for one channel (different lanes, or a
            # note/no-note split — the whole reason `assign()`/`_cids_for()`
            # return lists, not a single id) — rendering only `cids[0]` and
            # having the push loop's own `assign()` land on a different cid
            # would ship that other campaign's seat name and copy under
            # this pick's own `campaignId`/`seatId`. Every live cid for
            # this lead's channel gets its own render candidate here;
            # `preflight.judge_lead` renders each and keeps a result per
            # cid, and the push loop (below) pulls whichever one `assign()`
            # actually picks. Empty when there is no live cid at all (an
            # otherwise-unrouted lead) — the render gate then simply does
            # not run, per `preflight.judge_lead`'s own `render_candidates`
            # empty-tuple short-circuit.
            render_candidates = ()
            if ch == "LinkedIn" and cids:
                candidates = []
                for c in cids:
                    spec = preflight.spec_from_campaign_steps(campaigns[c].get("steps"))
                    if spec is not None:
                        candidates.append(
                            (c, spec, campaigns[c].get("name"),
                             campaigns[c].get("sender_first_name")))
                render_candidates = tuple(candidates)

            leads.append(preflight.Lead(
                person=q.person, company=q.company,
                # The TAB's declared requirement is the load-bearing half of
                # the hook gate (requirement #7): true even when a copy
                # parse misses {{outreach_hook}} but the tab still names it
                # in `require`.
                needs_hook=any(campaigns[c]["uses_hook"] or "outreach_hook" in req.get(c, [])
                              for c in cids),
                blocked=blocked,
                channel=ch,
                campaign_codes=campaign_codes,
                render_candidates=render_candidates))

        # A lookup from record id back to the Lead object `judge_lead`
        # mutated in place (the recipient timezone/state and the rendered
        # steps it carries) — `check_leads` below passes THESE SAME objects
        # through, so the mutations are already there by the time the push
        # loop needs them; this dict just makes them reachable per person
        # without a second pass over `leads`.
        leads_by_id: dict[str, "preflight.Lead"] = {l.record_id: l for l in leads}

        # WP6b gate context: account state (already-loaded companies, two
        # batched Attio reads — see `preflight.fetch_account_views`) and the
        # workspace lead cap (one Instantly analytics read). `strict` mirrors
        # the campaign gate above: an apply run that cannot count the cap
        # refuses every lead rather than pushing unverified.
        companies_by_id = {Attio.record_id(q.company): q.company
                           for _, q in batch if q.company is not None}
        # Review fix (2026-09-15): this read used to be unguarded — an
        # Attio outage mid-`referencing()` call raised straight out of
        # `execute()`, aborting the whole run before `_finish` ever wrote a
        # report, even though the sweep and campaign gate above had already
        # done real work worth recording. `account_views=None` is the exact
        # "not fetched" state `Gates`/`judge_lead` already know how to treat
        # as "this check cannot run" — degrade, never crash.
        catch_all_active: dict[str, bool] = {}
        li_active: dict[str, int] = {}
        try:
            account_views = preflight.fetch_account_views(
                self.attio, companies_by_id, catch_all_active_out=catch_all_active,
                linkedin_active_out=li_active)
        except AttioError as e:
            say(f"account views could not be fetched, account-state gate skipped "
                f"this run (never fatal): {e}")
            account_views = None
            catch_all_active = None
            li_active = None
        gates = preflight.Gates(
            today=date.today(), account_views=account_views,
            # Fleet capacity above and this cap alike: computed from the
            # EMAIL provider only, whatever else is in play this run
            # (11-linkedin-heyreach.md §1). `incoming` must count Email
            # leads ONLY — the LinkedIn engine has no workspace lead cap
            # (`UnipileProvider.lead_cap` is always None), so a
            # LinkedIn lead is never weighed against Smartlead/Instantly's
            # contact ceiling (`preflight.check_leads`'s own docstring).
            # Counting the whole mixed batch here inflated the number
            # `check_leads`' `gates.lead_cap is None` recompute never gets
            # a chance to fix, since this is always non-None (2026-09-17
            # fix).
            lead_cap=preflight.fetch_lead_cap(
                self.provider, incoming=sum(1 for l in leads if l.channel != "LinkedIn")),
            catch_all_active=catch_all_active, linkedin_active=li_active)
        icp = self.icp if self.icp is not None else load_icp()
        verdict = preflight.check_leads(self.provider, leads, icp=icp, gates=gates,
                                        strict=not self.attio.dry_run,
                                        linkedin_provider=self.linkedin_provider)
        report["preflight"] = _preflight_report(verdict)
        # `judge_lead` emits 'in_campaign' from WP15 on; 'in_instantly' is
        # accepted here too so an old run's fixtures and any lingering
        # historical report still dequeue the same way.
        dequeue = {f["record_id"] for f in verdict["failures"]
                   if f["code"] in ("in_instantly", "in_campaign")}
        held = {f["record_id"] for f in verdict["failures"]} - dequeue
        say(f"pre-flight: {verdict['checked']} leads checked, {len(held)} held, "
            f"{len(dequeue)} already enrolled")

        # Stage 3, `preflight`: arrives every id in `batch`. A lead failing
        # several checks stops under the FIRST by `PREFLIGHT_PRECEDENCE`, so
        # it lands in exactly one bucket; the rest of the story rides in
        # `detail`. `preflight:email` never fires on this path — stage 1's
        # `_email_ok` filter already removed anyone it would catch; the code
        # exists because `preflight.judge_lead` emits it and the standalone
        # `preflight` CLI (no upstream dispatch filter) reaches it, which
        # `test_ledger_preflight_email_code` proves with its own fixture.
        preflight_stage = led.stage("preflight", input="route")
        _ledger_safe(preflight_stage.arrive, [q.record_id for _, q in batch])
        fails_by_person: dict[str, list[dict]] = {}
        for f in verdict["failures"]:
            fails_by_person.setdefault(f["record_id"], []).append(f)
        precedence = {code: i for i, code in enumerate(PREFLIGHT_PRECEDENCE)}
        for rid, fails in fails_by_person.items():
            fails = sorted(fails, key=lambda f: precedence.get(f["code"], len(PREFLIGHT_PRECEDENCE)))
            first, rest = fails[0], [f["code"] for f in fails[1:]]
            detail = first["reason"]
            if rest:
                detail += "; also failed: " + ", ".join(rest)
            # An unmapped bare code falls back to the old `preflight:` guess
            # and, if that isn't a real reasons.py code either, raises
            # LedgerError inside `_ledger_safe` — fail closed, never a
            # silent bucket a new WP6b code could slip into unnoticed.
            code = PREFLIGHT_CODE.get(first["code"]) or f"preflight:{first['code']}"
            _ledger_safe(preflight_stage.stop, rid, code, detail)
        for fl in verdict["flags"]:
            flag_code = PREFLIGHT_FLAG_CODE.get(fl["code"], "preflight:icp_flag")
            _ledger_safe(preflight_stage.flag, fl["record_id"], flag_code, fl["reason"])
        for _, q in batch:
            if q.record_id not in fails_by_person:
                _ledger_safe(preflight_stage.pass_on, q.record_id)

        # Stage 4, `push`: arrives everyone who passed `preflight`. People in
        # `dequeue`/`held` were already decided at stage 3 — this loop's own
        # `continue` for them means they are never arrived here, so nothing
        # below may touch them again.
        push_stage = led.stage("push", input="preflight")

        # Compensation bookkeeping, spanning every segment this run (a
        # company's people can land in more than one segment, and "did
        # anyone here already succeed" is a whole-run question, not a
        # per-segment one). `company_prior_state` remembers each company's
        # `sweep_state` from BEFORE this run touched it — captured off the
        # same `q.company` dict `sweep()` loaded at the top of `execute`,
        # untouched by anything this run has written since. `company_
        # succeeded` is the set of companies with at least one real push
        # this run; a failed push there is left alone; the account is
        # already legitimately busy. `pending_rollbacks` collects every
        # push failure that happened AFTER its enrollment row was written,
        # to compensate once, after the whole push loop, rather than mid-
        # segment (a later segment's success for the same company must be
        # allowed to cancel an earlier segment's restore).
        company_prior_state: dict[str, str | None] = {}
        company_succeeded: set[str] = set()
        pending_rollbacks: list[dict] = []

        # ---- the pilot cap (decisions.md 2026-09-16 "Pilot plan"). Ranked
        # once, over every person who will arrive at `push` across the WHOLE
        # run (every `batch` member not already dequeued or held) — see the
        # "Order" section of this method's docstring for which order and
        # why. `capped_ids` names exactly the ones beyond the cap; nothing
        # else changes about who is routable, only who proceeds past arrival.
        # WPU9 (G14, round two F1): the suppression push, before the FIRST
        # LinkedIn push of this run — every person this run is about to
        # push on the LinkedIn channel, in one shot, rather than per
        # person. A no-op when `linkedin_provider` exposes no
        # `push_suppression` (an injected test double, say — see
        # `events.push_suppression`'s own docstring), so calling this
        # unconditionally whenever a LinkedIn push is in play is always
        # safe.
        if used_linkedin:
            li_person_ids = sorted({
                q.record_id for _, q in batch
                if q.record_id not in dequeue and q.record_id not in held
                and person_channels.get(q.record_id, "Email") == "LinkedIn"
            })
            if li_person_ids:
                report["suppression_push"] = _events.push_suppression(
                    self.linkedin_provider, self.attio, li_person_ids)

        capped_ids: set[str] = set()
        if max_push is not None:
            rank = ({rid: i for i, rid in enumerate(order)} if order is not None
                    else {q.record_id: i for i, q in enumerate(queued)})
            push_candidates = sorted(
                (q for _, q in batch if q.record_id not in dequeue and q.record_id not in held),
                key=lambda q: rank.get(q.record_id, len(rank)))
            capped_ids = {q.record_id for q in push_candidates[max_push:]}
            if capped_ids:
                say(f"pilot cap: {max_push} proceed to push, {len(capped_ids)} held for the next run")

        # ---- the per-lead push (sales hook x magnet, 2026-10-26). One
        # closure so the push loop below keeps its shape for every other
        # pick. Order: no send_vars -> per_lead_hold -> the 4-variable
        # payload -> missing_required -> already_enrolled -> magnet repeat
        # -> enroll and push, read back at once. `push_hold` and
        # `fact_expired` are never called: approved emails never expire.
        per_lead = report["per_lead"]
        per_lead_halted: list[str] = []
        hold_counter = {"push:review_pending": "held_review", "push:review_rejected": "held_review",
                        "push:per_lead_invalid": "held_per_lead_invalid",
                        "push:per_lead_stale": "held_per_lead_stale",
                        "push:magnet_already_sent": "held_magnet_repeat",
                        "push:campaign_retired": "held_campaign_retired"}

        def per_lead_stop(rid: str, code: str, detail: str = "") -> None:
            if code in hold_counter:
                report[hold_counter[code]] += 1
            per_lead["held"][code] = per_lead["held"].get(code, 0) + 1
            _ledger_safe(push_stage.stop, rid, code, detail)

        def push_per_lead(q: Queued, pick: str, pick_name: str, provider,
                          required_by_cid: dict) -> None:
            rid = q.record_id
            if per_lead_halted:
                report["failures"].append(f"{rid}: not pushed, per-lead pushes halted")
                per_lead_stop(rid, "push:failed",
                              f"not pushed: per-lead pushes halted after a failed read-back "
                              f"pause ({per_lead_halted[0]})")
                return
            sv = send_vars_for(q.person, pick_name)
            if not sv:
                per_lead_stop(rid, "push:review_pending",
                              f"no send_vars written for {pick_name} (review render)")
                return
            hold = sales_send.per_lead_hold(q.person, sv, pick_name, batch=batch_label,
                                            rendered_ids=per_lead_rendered)
            if hold:
                per_lead_stop(rid, *hold)
                return
            payload = lead_payload(q.person, q.company, channel="Email", send_vars=sv,
                                   per_lead=True)
            missing = missing_required(payload, required_by_cid.get(pick, []))
            if missing:
                report["held_missing_variables"] += 1
                for v in missing:
                    report["missing_variables"][v] = report["missing_variables"].get(v, 0) + 1
                per_lead_stop(rid, "push:missing_variable", ", ".join(missing))
                return
            if pick in history[rid]["campaign_ids"]:
                report["already_enrolled"] += 1
                self._remove_entry(q)
                per_lead_stop(rid, "push:already_enrolled")
                return
            magnet = str(sv.get(sales_send.SV_MAGNET) or "").strip()
            if magnet in history[rid]["magnets"]:
                per_lead_stop(rid, "push:magnet_already_sent",
                              f"magnet {magnet} was already sent to {rid}")
                return
            company_id = Attio.record_id(q.company) if q.company else None
            if company_id is not None and company_id not in company_prior_state:
                company_prior_state[company_id] = Attio.value(q.company, "sweep_state")
            try:
                self._enroll_and_push(q, pick, campaigns[pick]["name"], payload,
                                      provider=provider, channel="Email",
                                      extra_values=sales_send.enrollment_values(sv),
                                      readback=True)
            except ReadbackPaused as e:
                # Pushed and enrolled, now paused before its send: the
                # account is legitimately busy, nothing is rolled back.
                per_lead["paused"].append({"email": payload["email"], "field": e.field})
                if company_id is not None:
                    company_succeeded.add(company_id)
                per_lead_stop(rid, "push:readback_paused", str(e)[:300])
                return
            except ReadbackPauseFailed as e:
                per_lead_halted.append(payload["email"])
                per_lead["pause_failed"].append({"email": payload["email"], "campaign": pick_name,
                                                 "field": e.field, "why": e.why})
                report["failures"].append(f"{rid}: {e}"[:300])
                if company_id is not None:
                    company_succeeded.add(company_id)
                say(f"!!! {payload['email']}: {e}")
                per_lead_stop(rid, "push:failed", f"!!! {e}"[:300])
                return
            except PushHeld as e:
                detail = str(e.original)[:160]
                report["failures"].append(f"{rid}: {detail}")
                per_lead_stop(rid, "push:held_unknown", detail)
                _ledger_safe(push_stage.flag, rid, "push:held_no_rollback",
                            f"enrollment {e.enrollment_id} left as-is; order_key={e.order_key}")
                return
            except PushFailed as e:
                detail = str(e.original)[:160]
                report["failures"].append(f"{rid}: {detail}")
                per_lead_stop(rid, "push:failed", detail)
                pending_rollbacks.append({"person_id": rid, "enrollment_id": e.enrollment_id,
                                          "company_id": e.company_id or company_id})
                return
            except Exception as e:      # noqa: BLE001
                detail = str(e)[:160]
                report["failures"].append(f"{rid}: {detail}")
                per_lead_stop(rid, "push:failed", detail)
                return
            report["routed"] += 1
            stats = report["by_campaign"].setdefault(pick, {"name": campaigns[pick]["name"], "routed": 0})
            stats["routed"] += 1
            if company_id is not None:
                company_succeeded.add(company_id)
            _ledger_safe(push_stage.pass_on, rid)
            ids = sales_send.enrollment_values(sv)
            per_lead["sends"].append({
                "record_id": rid, "email": payload["email"], "campaign_id": pick,
                "campaign": pick_name, "hook_id": ids["hook_id"], "magnet_id": ids["magnet_id"],
                "config_version": ids["config_version"],
                "subject_1": payload["custom_variables"]["subject_1"]})

        for key, seg in sorted(segments.items(), key=lambda kv: -kv[1].size):
            entry = plan.get(key) or {"campaigns": [], "require": []}
            cids = live_plan.get(key) or []
            if not cids:
                report["unrouted_people"] += seg.size
                report["unrouted_segments"].append({"key": key, "count": seg.size})
                if key not in plan:
                    for q in seg.people:
                        _ledger_safe(route_stage.stop, q.record_id, "route:unrouted_segment")
                else:
                    detail = ", ".join(sorted(entry["campaigns"]))
                    for q in seg.people:
                        _ledger_safe(route_stage.stop, q.record_id,
                                    "route:campaign_failed_preflight", detail)
                continue

            # WPL2 (2026-09-16): the segment's live cids split by channel —
            # one segment can hold both an Email and a LinkedIn person, and
            # each is only ever offered THEIR OWN channel's options
            # (requirement #4). A person whose channel has NO live cid here
            # (the segment has live campaigns, just none for their channel)
            # never claimed a `route` pass — `route:unrouted_segment` names
            # them individually rather than the whole segment being counted
            # ok because ONE channel's slice of it happened to have options.
            email_cids_seg = [c for c in cids if self.channel_for(c) != "LinkedIn"]
            li_cids_seg = [c for c in cids if self.channel_for(c) == "LinkedIn"]

            def _cids_for(ch: str) -> list[str]:
                return li_cids_seg if ch == "LinkedIn" else email_cids_seg

            def _person_cids(q) -> list[str]:
                return narrow_to_person(_cids_for(person_channels.get(q.record_id, "Email")),
                                        q.record_id, person_campaigns)

            for q in seg.people:
                if _person_cids(q):
                    _ledger_safe(route_stage.pass_on, q.record_id)
                elif person_campaigns.get(q.record_id) in entry["campaigns"]:
                    # The planner's one campaign for this person is in the
                    # segment but not live (failed the campaign gate): held
                    # under the segment-level code, never re-routed.
                    report["unrouted_people"] += 1
                    _ledger_safe(route_stage.stop, q.record_id,
                                "route:campaign_failed_preflight",
                                person_campaigns[q.record_id])
                else:
                    report["unrouted_people"] += 1
                    _ledger_safe(route_stage.stop, q.record_id, "route:unrouted_segment")

            routed_seg_people = [q for q in seg.people if _person_cids(q)]

            people = []
            for q in routed_seg_people:
                if q.record_id in dequeue:
                    report["already_in_instantly"] += 1
                    self._remove_entry(q)
                    continue
                if q.record_id in held:
                    report["held_preflight"] += 1
                    continue
                people.append(q)
            _ledger_safe(push_stage.arrive, [q.record_id for q in people])

            # The pilot cap is applied right at arrival: a capped person did
            # reach push (they passed dispatch/route/preflight, were never
            # dequeued or held), they simply don't proceed past it this run.
            # No enrollment write, no queue removal — `continue`-equivalent
            # via exclusion from `people` before `assign()` ever sees them.
            # The cap is a property of the WHOLE run, never of a channel
            # (decisions.md 2026-09-16 "Pilot plan" + WPL2): `capped_ids` was
            # already ranked once above, over every channel's push
            # candidates together.
            if capped_ids:
                capped_here = [q for q in people if q.record_id in capped_ids]
                if capped_here:
                    people = [q for q in people if q.record_id not in capped_ids]
                    for q in capped_here:
                        report["capped"] += 1
                        _ledger_safe(push_stage.stop, q.record_id, "dispatch:pilot_cap")

            # Group by channel and run `assign()` once per group, over only
            # THAT channel's live cids (requirement #4) — a segment mixing
            # both channels' people must never let a LinkedIn person's
            # history collide with an Email campaign's load, or the reverse.
            # Grouped by (channel, the person's own campaign options): with
            # `person_campaign` each pinned person forms a one-option group
            # with everyone pinned to the same campaign; unpinned people keep
            # the channel's full set and its even split.
            by_channel: dict[tuple[str, tuple[str, ...]], list[Queued]] = {}
            for q in people:
                group = (person_channels.get(q.record_id, "Email"), tuple(_person_cids(q)))
                by_channel.setdefault(group, []).append(q)

            for (ch, group_cids_t), group_people in by_channel.items():
                group_cids = list(group_cids_t)
                options = [(cid, campaigns[cid]["token"]) for cid in group_cids]
                # THIS segment's own routing row union each live campaign's
                # copy — see `required_for`'s docstring for why this is
                # never a global per-cid table.
                required_by_cid = {cid: required_for(entry, cid, campaigns) for cid in group_cids}
                tried = [history[q.record_id]["tokens"] for q in group_people]
                picks = assign(tried, options)     # even split over who actually goes

                for q, pick in zip(group_people, picks):
                    if pick is None:
                        report["exhausted_use_cases"] += 1
                        _ledger_safe(push_stage.stop, q.record_id, "push:exhausted_use_cases")
                        continue
                    provider = self.provider_for(pick)
                    # The missing-variable guard. A campaign's Required set is
                    # the tab's declared names UNION whatever `pick`'s own copy
                    # actually references (`required_by_cid` just above, from
                    # `preflight.copy_required_vars`) — the tab alone used to
                    # under-declare a copy that wrote {{location}} on its own. A
                    # lead short of one would receive copy with a hole in it, so
                    # it is held — counted, still queued, routed the day the fact
                    # lands. The payload is built FIRST and judged second, on
                    # THIS person's own channel (`lead_payload(..., channel=ch)`)
                    # — the names the tab and the copy use are the sending
                    # platform's rendering names, not Attio slugs, so only the
                    # thing actually pushed can answer whether a variable is
                    # there (`resolve_required`).
                    # WPU9: the LinkedIn engine order's own nested key,
                    # built for every LinkedIn-channel push (the engine is
                    # the only LinkedIn provider) — an Email push never
                    # computes or passes `engine` at all, so its payload
                    # shape is exactly what it always was
                    # (test_dispatch_cap.py's existing assertions never
                    # move).
                    engine = None
                    if ch == "LinkedIn":
                        engine_lead = leads_by_id.get(q.record_id)
                        if engine_lead is not None:
                            # Review fix (WPU9): `pick` is `assign()`'s own
                            # choice among every live cid this lead's
                            # channel had — not necessarily the one
                            # pre-flight's render gate rendered first. Pull
                            # THIS pick's own rendered copy
                            # (`rendered_steps_by_cid`, one entry per cid
                            # that rendered clean); a pick whose render
                            # never succeeded (a sibling cid's copy did,
                            # which is the only way pre-flight let this
                            # lead through at all) is held here rather than
                            # shipped with a DIFFERENT campaign's seat name
                            # and invitation text under this pick's own
                            # `campaignId`/`seatId`.
                            rendered = engine_lead.rendered_steps_by_cid.get(pick)
                            if rendered is None and engine_lead.render_candidates:
                                report["held_missing_variables"] += 1
                                _ledger_safe(
                                    push_stage.stop, q.record_id, "push:missing_variable",
                                    f"{pick}: no valid rendered LinkedIn copy for this pick "
                                    "(a different live campaign for this lead rendered clean)")
                                continue
                            if rendered is not None:
                                engine_lead.rendered_steps = rendered
                            engine = engine_order_facts(engine_lead, campaigns[pick])
                    # R4/R7: an Email pick's variables come from its person's
                    # `send_vars` written for THIS campaign, never from the
                    # routing file. Copy that uses a per-pick variable is
                    # gated on Luka's approval; without `send_vars` for this
                    # campaign there is nothing approved to send, so it holds
                    # `push:review_pending` before the guard would call its
                    # listing facts missing.
                    pick_name = campaigns[pick]["name"] or pick
                    if ch == "Email" and str(pick) in sales_send.RETIRED_SALES_CAMPAIGNS:
                        # F15.12: never a push into a retired sales campaign,
                        # approved or not, whatever queue entry led here.
                        per_lead_stop(q.record_id, "push:campaign_retired",
                                      f"{pick_name} ({pick}) is a retired sales campaign")
                        continue
                    if ch == "Email" and campaigns[pick].get("per_lead_copy"):
                        push_per_lead(q, pick, pick_name, provider, required_by_cid)
                        continue
                    sv = send_vars_for(q.person, pick_name) if ch == "Email" else {}
                    gated = ch == "Email" and uses_pick_vars(campaigns[pick].get("copy_required_vars"))
                    if gated and not sv:
                        report["held_review"] += 1
                        _ledger_safe(push_stage.stop, q.record_id, "push:review_pending",
                                    f"no send_vars written for {pick_name} (review render)")
                        continue
                    payload = lead_payload(q.person, q.company, channel=ch, engine=engine,
                                           send_vars=sv)
                    missing = missing_required(payload, required_by_cid.get(pick, []))
                    if missing:
                        report["held_missing_variables"] += 1
                        for v in missing:
                            report["missing_variables"][v] = \
                                report["missing_variables"].get(v, 0) + 1
                        _ledger_safe(push_stage.stop, q.record_id, "push:missing_variable",
                                    ", ".join(missing))
                        continue
                    if pick in history[q.record_id]["campaign_ids"]:
                        # Enrolled in this exact campaign already — a survivor of a
                        # half-finished run. Finish the removal, never re-push.
                        report["already_enrolled"] += 1
                        self._remove_entry(q)
                        _ledger_safe(push_stage.stop, q.record_id, "push:already_enrolled")
                        continue
                    # R4/R7: the approved email, exactly. `review.push_hold`
                    # holds a gated pick whose `send_vars` expired
                    # (`push:fact_expired`), whose `hook_status` is not
                    # approved, or whose stored `review_email` is not this
                    # push's own render (`push:review_pending` /
                    # `push:review_rejected`): an approval never carries
                    # over to text Luka did not see. Held before any write:
                    # nothing is enrolled and the queue entry stays.
                    if gated:
                        hold = review.push_hold(
                            q.person, sv, pick_name,
                            review.step_one_judged(campaigns[pick].get("steps")),
                            payload, datetime.now(timezone.utc))
                        if hold:
                            code, why = hold
                            report["held_fact_expired" if code == "push:fact_expired"
                                   else "held_review"] += 1
                            _ledger_safe(push_stage.stop, q.record_id, code, why)
                            continue
                    # Snapshot this company's sweep_state the FIRST time this
                    # run touches it, before any write of ours can have changed
                    # it — the value a failed push here would need to restore.
                    company_id = Attio.record_id(q.company) if q.company else None
                    if company_id is not None and company_id not in company_prior_state:
                        company_prior_state[company_id] = Attio.value(q.company, "sweep_state")
                    try:
                        self._enroll_and_push(q, pick, campaigns[pick]["name"], payload,
                                              provider=provider, channel=ch)
                    except PushHeld as e:
                        # WPU9 (review F8): an UNKNOWN submission outcome —
                        # never a rejection. The row is HELD; the
                        # enrollment is NEVER rolled back to 'Never sent'
                        # (nothing appended to `pending_rollbacks`) — a
                        # lost response after a committed enrollment must
                        # not read as "never enrolled" and release
                        # cross-channel exclusion this person may still
                        # legitimately be holding.
                        detail = str(e.original)[:160]
                        report["failures"].append(f"{q.record_id}: {detail}")
                        _ledger_safe(push_stage.stop, q.record_id, "push:held_unknown", detail)
                        _ledger_safe(push_stage.flag, q.record_id, "push:held_no_rollback",
                                    f"enrollment {e.enrollment_id} left as-is; "
                                    f"order_key={e.order_key}")
                        continue
                    except PushFailed as e:
                        detail = str(e.original)[:160]
                        report["failures"].append(f"{q.record_id}: {detail}")
                        _ledger_safe(push_stage.stop, q.record_id, "push:failed", detail)
                        pending_rollbacks.append({
                            "person_id": q.record_id,
                            "enrollment_id": e.enrollment_id,
                            "company_id": e.company_id or company_id,
                        })
                        continue
                    except Exception as e:
                        detail = str(e)[:160]
                        report["failures"].append(f"{q.record_id}: {detail}")
                        _ledger_safe(push_stage.stop, q.record_id, "push:failed", detail)
                        continue
                    report["routed"] += 1
                    stats = report["by_campaign"].setdefault(
                        pick, {"name": campaigns[pick]["name"], "routed": 0})
                    stats["routed"] += 1
                    if company_id is not None:
                        # A real push landed here this run — the account is
                        # legitimately busy now, whatever anyone else at the
                        # same company does; never restore it once this is true.
                        company_succeeded.add(company_id)
                    _ledger_safe(push_stage.pass_on, q.record_id)
            say(f"routed segment: {key} ({seg.size})")

        # `report["pushed"]` sums every provider ACTUALLY USED this run
        # (WPL2, 2026-09-16) — the email provider always, the LinkedIn one
        # too when a LinkedIn campaign was in play — rather than assuming a
        # single provider for the whole run. Dry only when EVERY used
        # provider is dry; otherwise `routed` minus however many of those
        # pushes each used provider itself skipped (no api_key, say).
        used_providers = [self.provider] + ([self.linkedin_provider] if used_linkedin else [])
        report["pushed"] = (
            0 if all(getattr(p, "dry_run", True) for p in used_providers)
            else report["routed"] - sum(getattr(p, "pushes_skipped", 0) for p in used_providers)
        )

        # WPU9: two SEPARATE numbers (`--max-push N` bounds the first,
        # never the second — see the report skeleton's own comment above).
        # `enrollments_created` is exactly `report["routed"]` — every
        # successful `_enroll_and_push` call this run, across every
        # channel and provider, dry or apply; that IS the thing the pilot
        # cap counts against. `invitations_sent` is read from
        # `provider.analytics()` for every USED provider that exposes one
        # and reports a recognisable count; a provider with no such field,
        # or none at all, contributes 0 with a note rather than a guess.
        report["enrollments_created"] = report["routed"]
        invitations_sent = 0
        invitations_notes: list[str] = []
        for p in used_providers:
            analytics_fn = getattr(p, "analytics", None)
            if analytics_fn is None:
                continue
            if getattr(p, "reports_invitations", True) is False:
                # An email provider that says it never carries an
                # invitations count (`SmartleadProvider`): its analytics are
                # a full scan of every campaign, already read once this run
                # for the lead cap, so it is not read a second time here.
                invitations_notes.append(
                    f"{getattr(p, 'name', p)}: email provider, no invitations count (not read)")
                continue
            try:
                rows = analytics_fn() or []
            except Exception as e:      # noqa: BLE001 — a report figure never crashes the run
                invitations_notes.append(f"{getattr(p, 'name', p)}: analytics() raised: {e}")
                continue
            found = False
            for row in rows:
                if not isinstance(row, dict):
                    continue
                for key in ("invitations_sent", "invites_sent", "requests_sent"):
                    value = row.get(key)
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        invitations_sent += value
                        found = True
            if not found:
                invitations_notes.append(
                    f"{getattr(p, 'name', p)}: analytics() carried no recognised "
                    f"invitations-sent field")
        report["invitations_sent"] = invitations_sent
        if invitations_notes:
            report["invitations_sent_note"] = "; ".join(invitations_notes)

        # ---- compensate every push that failed after its enrollment wrote
        # See the `PUSH_FAILED_ENROLLMENT_OUTCOME`/`PushFailed` comment
        # above `Dispatcher` for why this exists and why it never reorders
        # write-then-push. Two independent repairs per failure: close the
        # dangling enrollment row (always), and — once per company, only
        # when NOBODY at that company actually went out this run — put the
        # company's sweep_state back exactly where this run found it. A dry
        # run counts what it would do and writes nothing, the same contract
        # `attio.create`/`attio.merge` already keep everywhere else.
        rollbacks = {"enrollments_closed": 0, "accounts_restored": 0, "failures": []}
        restored_companies: set[str] = set()
        for item in pending_rollbacks:
            pid, eid, cid = item["person_id"], item["enrollment_id"], item["company_id"]
            if self.attio.dry_run:
                rollbacks["enrollments_closed"] += 1
                _ledger_safe(push_stage.flag, pid, "push:rolled_back",
                            f"dry run: would close as {PUSH_FAILED_ENROLLMENT_OUTCOME}")
            elif eid is None:
                # Apply run, but no enrollment id came back to compensate
                # (a duck-typed `create()` that returned no id) — nothing
                # was confirmed written, so there is nothing to close.
                pass
            else:
                try:
                    self.attio.merge(ENROLLMENTS, eid,
                                     {"outcome": PUSH_FAILED_ENROLLMENT_OUTCOME})
                except Exception as ce:
                    detail = str(ce)[:160]
                    rollbacks["failures"].append(f"{pid}: enrollment {eid} close failed: {detail}")
                    _ledger_safe(push_stage.flag, pid, "push:rollback_failed", detail)
                else:
                    rollbacks["enrollments_closed"] += 1
                    _ledger_safe(push_stage.flag, pid, "push:rolled_back",
                                f"enrollment {eid} closed as {PUSH_FAILED_ENROLLMENT_OUTCOME}")

            if not cid or cid in company_succeeded or cid in restored_companies:
                continue
            restored_companies.add(cid)
            prior = company_prior_state.get(cid)
            if self.attio.dry_run:
                rollbacks["accounts_restored"] += 1
                continue
            if not prior:
                # Nothing to restore TO — the account carried no explicit
                # sweep_state before this run either, so there is no prior
                # value a write could bring back. Still counted: the
                # account's state is, correctly, exactly what it was.
                rollbacks["accounts_restored"] += 1
                continue
            try:
                self.attio.merge("companies", cid, {"sweep_state": prior})
            except Exception as ce:
                detail = str(ce)[:160]
                rollbacks["failures"].append(f"company {cid}: restore to {prior!r} failed: {detail}")
                _ledger_safe(push_stage.flag, pid, "push:rollback_failed", detail)
            else:
                rollbacks["accounts_restored"] += 1
        report["rollbacks"] = rollbacks

        # A Draft campaign is never failed by pre-flight (`preflight.
        # judge_campaign`: `preflight:draft_needs_activation`), so `live_plan`
        # can and does route leads into one — the provider holds them but
        # never sends until the campaign is activated, and refuses to
        # activate a campaign with no leads. This is the list that closes
        # the loop: exactly the Draft campaigns THIS run pushed at least one
        # lead into (dry run counts too — `stats["routed"]` is every
        # successful `_enroll_and_push` call, apply or dry), so the go step
        # knows precisely which ids to activate next — and, since WPL2, on
        # WHICH PROVIDER (`channel_for(cid)`: the LinkedIn engine for a
        # LinkedIn draft, the email provider's activate otherwise).
        # Activation itself is never done here — see
        # `Instantly.update_campaign`'s own never-activate guard and
        # tools/ingest/CLAUDE.md.
        report["needs_activation"] = [
            {"campaign_id": cid, "name": stats["name"], "pushed": stats["routed"],
             "channel": self.channel_for(cid)}
            for cid, stats in report["by_campaign"].items()
            if campaigns.get(cid, {}).get("status") == 'draft' and stats["routed"] > 0
        ]
        pushed_by_lane: dict[str, int] = {}
        for cid, stats in report["by_campaign"].items():
            lane = _lane_of(stats.get("name")) or "other"
            if self.channel_for(cid) == "LinkedIn":
                lane = f"li/{lane}"
            pushed_by_lane[lane] = pushed_by_lane.get(lane, 0) + stats["routed"]
        report["pushed_by_lane"] = pushed_by_lane
        _report_silent_failures(report)
        return _finish(report)

    def _enroll_and_push(self, q: Queued, campaign_id: str,
                         campaign_name: str | None,
                         payload: dict | None = None, *,
                         provider=None, channel: str = "Email",
                         extra_values: dict | None = None,
                         readback: bool = False) -> None:
        # `provider` defaults to the email provider — every call site before
        # WPL2 omitted it, and every one of those must keep behaving exactly
        # as before. `execute`'s per-channel push loop passes the campaign's
        # OWN provider (`self.provider_for(pick)`) and channel explicitly.
        provider = provider if provider is not None else self.provider
        # The SAME payload the push guard judged, passed through rather than
        # rebuilt — a second build could differ from the one that was checked.
        payload = lead_payload(q.person, q.company, channel=channel) if payload is None else payload
        first, last = payload["first_name"], payload["last_name"]
        # Provider-neutral write (WP15/WPL2): the enrollment carries the
        # PASSED-IN provider's OWN id column plus a `provider` select, never
        # `instantly_campaign_id` (or `smartlead_campaign_id`) under any
        # other name — a Smartlead push never touches Instantly's column.
        # A LinkedIn engine push (`unipile`) writes NO provider-id column at
        # all (`enrollment_id_slug` answers None): `provider: "unipile"`,
        # `channel: "LinkedIn"`, and its `campaign_name` is its identity
        # (context/process/12-linkedin-engine-prd.md §5.3 row 1).
        # `self._history` reads this same `provider`/`channel` pair back on
        # the next run (its own "OWN provider, not the run's default" fix).
        # An unknown provider name raises ValueError here, before the push,
        # exactly as it always has.
        name = getattr(provider, "name", "instantly")
        id_slug = enrollment_id_slug(name)
        values = {
            "name": f"{(first + ' ' + last).strip() or 'Unknown'} — {campaign_name or campaign_id}",
            "person": [{"target_object": "people", "target_record_id": q.record_id}],
            **({"company": [{"target_object": "companies",
                             "target_record_id": Attio.record_id(q.company)}]}
               if q.company else {}),
            "campaign_name": campaign_name or campaign_id,
            **({id_slug: campaign_id} if id_slug is not None else {}),
            "provider": name,
            "enrolled_date": date.today().isoformat(),
            "outcome": "Active",
            "channel": channel,
            # Sales hook x magnet: hook_id, magnet_id, config_version on the
            # per-lead enrollment (create-only text fields, schema DS-2).
            **(extra_values or {}),
        }
        try:
            created = self.attio.create(ENROLLMENTS, values)
        except AttioCreateUnconfirmed:
            # 2026-10-16: a create that got a 5xx or no answer is never sent
            # twice (a second POST can make a second enrollment). Attio may
            # have made it: read it back and, if it is there, push against it
            # (a push failure then rolls it back as usual). Not there: the
            # original error, a failed push with nothing written.
            created = self._enrollment_made(q, values)
            if created is None:
                raise
        # `None` on a dry run (`attio.create` skips the write and returns
        # `None`) — there is then nothing a later `PushFailed` could point
        # at to compensate, which is exactly right: nothing was written.
        enrollment_id = Attio.record_id(created["data"]) if created else None
        if enrollment_id is None and not getattr(self.attio, "dry_run", True):
            observe.problem("dispatch: pushed a lead with no Attio enrollment", tool="ingest.dispatch",
                            person=q.record_id, campaign_id=campaign_id, channel=channel)
        # Every fact we hold rides along as a custom variable. Code never
        # learns which ones matter — copy references what it needs, so a new
        # personalization idea is an Attio write plus a line of copy, never a
        # deploy. The email providers take scalars only (`flatten`
        # guarantees that); the LinkedIn payload's own reduced
        # `custom_variables` (`lead_payload`'s `channel="LinkedIn"` branch)
        # is built the same way, just smaller.
        try:
            # A refusal answered with a 2xx (blocked, unsubscribed, already
            # in another campaign) reads False: it is a failed push, never
            # a sent one (bug sweep 2026-10-09 #30).
            if not provider.add_lead(campaign_id, payload):
                raise RuntimeError(f"{name} refused the lead (add_lead returned False)")
        except Exception as e:
            # The enrollment row above is now the "wrote before the push"
            # exposure. WPU9: for the Unipile provider specifically, a
            # definite rejection and an unknown submission outcome are
            # DIFFERENT answers (review F8, round two F5) — only a
            # definite rejection may compensate. The import is lazy and
            # best-effort: an environment with no `tools.linkedin` package
            # (or a still-landing `engine_client.py`) must never crash
            # every OTHER provider's ordinary push failure just because it
            # tried to check a type it cannot import — that is exactly the
            # generic `PushFailed` path every provider has always used.
            company_id = Attio.record_id(q.company) if q.company else None
            try:
                from tools.linkedin import engine_client
            except ImportError:
                engine_client = None
            if engine_client is not None and isinstance(e, engine_client.EngineUnknown):
                raise PushHeld(e, enrollment_id, company_id, e.order_key) from e
            raise PushFailed(e, enrollment_id, company_id) from e
        outcome = None
        if readback and not getattr(provider, "dry_run", True) and getattr(provider, "api_key", None):
            # A dry run (or no key) pushed nothing, so there is nothing to
            # read back. The lead is enrolled either way: its queue entry
            # goes, then a mismatch raises.
            outcome = self._read_back(provider, campaign_id, campaign_name, payload,
                                      enrollment_id)
        self._remove_entry(q)
        if outcome is not None:
            raise outcome

    def _read_back(self, provider, campaign_id: str, campaign_name: str | None,
                   payload: dict, enrollment_id: str | None) -> Exception | None:
        """The per-push read-back (ruled 2026-10-26): right after `add_lead`,
        compare Smartlead's 4 fields with the approved text. Equal: None. A
        mismatch (or a lead that cannot be read twice: fail closed): pause
        that one lead, fenced to the 4 magnet campaigns and `dev-e2e/`, set
        the enrollment outcome `Paused`, and return `ReadbackPaused`. A
        pause the fence refuses, or that fails, returns
        `ReadbackPauseFailed`."""
        email = payload["email"]
        try:
            res = sales_send.readback_lead(provider, email, payload["custom_variables"],
                                           sleep=self.sleep)
        except Exception as e:      # noqa: BLE001: a read-back that cannot run fails closed
            res = {"ok": False, "field": "unreadable", "error": str(e)[:160]}
        if res.get("ok"):
            return None
        field = res.get("field") or "unreadable"
        if not sales_send.pause_allowed(campaign_name):
            return ReadbackPauseFailed(field, f"the pause fence refused {campaign_name!r} "
                                              f"(only the 4 magnet campaigns and dev-e2e/)")
        try:
            paused = provider.pause_lead(campaign_id, email)
        except json.JSONDecodeError as e:
            # PROBE-0: some Smartlead POSTs answer 2xx with a non-JSON text
            # body, which `_request`'s json.loads raises on AFTER the 2xx.
            # The read-back just parsed `GET /leads/?email=` (the lookup
            # pause_lead makes first), so a decode error here is the pause
            # POST's own 2xx body: the pause landed. An unreadable lead gets
            # no such benefit of the doubt (its GET may be what fails).
            if field == "unreadable":
                return ReadbackPauseFailed(field, f"pause_lead raised: {e}"[:200])
            paused = True
        except Exception as e:      # noqa: BLE001
            return ReadbackPauseFailed(field, f"pause_lead raised: {e}"[:200])
        if not paused:
            return ReadbackPauseFailed(field, "pause_lead returned False")
        note = ""
        if enrollment_id is not None:
            try:
                self.attio.merge(ENROLLMENTS, enrollment_id, {"outcome": sales_send.PAUSED})
            except Exception as e:      # noqa: BLE001: the lead is paused; the row is a report line
                note = f"lead paused, enrollment {enrollment_id} outcome write failed: {e}"[:200]
        return ReadbackPaused(field, note)

    def _enrollment_made(self, q: Queued, values: dict) -> dict | None:
        """The enrollment an unconfirmed create (`AttioCreateUnconfirmed`)
        made after all, as `create` would have returned it, or None: one
        read of the person's enrollments for a row with this campaign,
        provider, channel and today's date, still Active. A read that fails
        is None too (the push then fails as it always did)."""
        try:
            rows = self.attio.referencing(ENROLLMENTS, "person", [q.record_id])
        except Exception:       # noqa: BLE001 — the caller re-raises the create's own error
            return None
        for row in rows or []:
            if all(Attio.value(row, k) == values[k]
                   for k in ("campaign_name", "provider", "channel", "enrolled_date", "outcome")):
                return {"data": row}
        return None

    def _remove_entry(self, q: Queued) -> None:
        """Removes ALL of the person's queue entries, never only one."""
        entry_ids = q.entry_ids or ((q.entry_id,) if q.entry_id else ())
        if not entry_ids:
            return
        if self.attio.dry_run:
            self.attio.writes_skipped += len(entry_ids)
            return
        list_id = self._queue_list_id()
        for entry_id in entry_ids:
            self.attio._request("DELETE", f"/lists/{list_id}/entries/{entry_id}")


def planner_writeback(planner_run: str, report: dict, *, attio=None, apply: bool = False) -> dict:
    """tools/planner is built in parallel (WP5). Import it ONLY inside a
    try/except and tolerate the signature: a mismatch must be a line in
    the run report, never a crash on the dispatch hot path.

    CONTRACT asked of WP5:
        tools.planner.writeback(report: dict, *, planner_run: str,
                                attio=None, apply: bool = False) -> dict

    `writeback` may be a function on the package or a submodule exposing
    one; both are accepted. Unsupported kwargs are dropped via
    inspect.signature, and a bare fn(report) is the last fallback.

    Returns {"called": bool, "reason": str, "result": ...} and never raises:
    every way this can go wrong (the package doesn't exist yet, it exists
    but has no writeback, the signature doesn't match, the call itself
    raises) is a line in the returned dict, not an exception out of
    `execute`.
    """
    import importlib
    try:
        planner_pkg = importlib.import_module("tools.planner")
    except ImportError as e:
        return {"called": False, "reason": f"tools.planner not importable: {e}", "result": None}

    fn = getattr(planner_pkg, "writeback", None)
    if fn is not None and not callable(fn):
        # `writeback` resolved to a submodule (tools/planner/writeback.py)
        # rather than a function on the package itself — look one level in.
        fn = getattr(fn, "writeback", None)
    if not callable(fn):
        return {"called": False, "reason": "tools.planner exposes no callable writeback()",
               "result": None}

    import inspect
    offered = {"planner_run": planner_run, "attio": attio, "apply": apply}
    try:
        params = inspect.signature(fn).parameters
        accepted = {k: v for k, v in offered.items() if k in params}
    except (TypeError, ValueError):
        accepted = {}          # a signature inspect can't read: fall back to fn(report)

    try:
        result = fn(report, **accepted) if accepted else fn(report)
    except Exception as e:          # noqa: BLE001 — any failure here is a report line, not a crash
        return {"called": False, "reason": f"tools.planner.writeback raised: {e}", "result": None}
    return {"called": True, "reason": "ok", "result": result}


def _coverage(seg: Segment) -> dict[str, int]:
    """Which variables only *some* of this segment has.

    Universal variables are omitted — the agent needs the gaps, not a wall of
    100%s. This is what lets it see "only 12 of 143 have
    `company_leasing_response_days`" *before* routing them into copy that
    depends on it, instead of discovering it in the report afterwards.
    """
    counts: dict[str, int] = collections.Counter()
    for q in seg.people:
        for name in flatten(q.person, q.company):
            counts[name] += 1
    return {k: v for k, v in sorted(counts.items()) if v < seg.size}


def _sample_titles(seg: Segment, n: int = 5) -> list[str]:
    """Real titles from the segment. The key is coarse by design, so the agent
    needs a look at the raw material to judge which pain actually lands."""
    seen: list[str] = []
    for q in seg.people:
        title = Attio.value(q.person, "job_title")
        if title and title not in seen:
            seen.append(title)
        if len(seen) >= n:
            break
    return seen


# ───────────────────────────────────────────────────────────────────────── cli

def verdict(report: dict) -> tuple[int, list[str]]:
    """The CLI's exit code for one finished `execute` report, plus the lines
    it should write to stderr. Pure: no printing, no I/O, so the rule itself
    has fixture tests (`test_ingest.test_dispatch_exit_codes`).

    THE RULE (2026-09-15). `execute` already routes AROUND a failed campaign:
    the leads bound only for it stop with `route:campaign_failed_preflight`
    and everything else is pushed. Exiting 1 on that made the day's batch loop
    hard-stop over a campaign nobody was waiting on. So exit 1 only when:

      * the run is UNBALANCED — the ledger law, never negotiable; or
      * pre-flight failed AND nothing could be routed at all, which is
        either every routed campaign failing (nobody has anywhere to go) or
        lead failures with zero pushes (dry pushes count — a dry run routes
        into `routed`, `pushed` stays 0 by construction).

    Anything else balanced is a partial day, which is a normal day: exit 0,
    and say on stderr which campaigns were routed around so the problem is
    still loud. The CHECKS THEMSELVES ARE UNCHANGED — this only decides what
    the exit code means; who gets pushed was already decided upstream.
    """
    lines: list[str] = []
    unbalanced = not report.get("balanced", True)
    if unbalanced:
        rendered = report.get("ledger_rendered", "")
        if rendered:
            lines.append(rendered)
        lines.append("UNBALANCED: " + "; ".join(report.get("unbalanced", [])))

    pf = report.get("preflight") or {}
    campaigns = pf.get("campaigns") or {}
    lead_failures = (pf.get("leads") or {}).get("failures") or []
    failed = [(cid, c) for cid, c in campaigns.items() if c.get("failures")]
    n_campaign = sum(len(c.get("failures") or []) for c in campaigns.values())
    # A dry run never pushes (`pushed` is 0 by construction), so `routed` —
    # the count of people enroll-and-pushed, dry or not — is what "something
    # got through" means on both paths. R4/R7 (2026-10-05): a pick held
    # only for Luka's approval (`held_review`) or for facts that went stale
    # (`held_fact_expired`, re-researched next run) passed every check and
    # has its campaign; both are the expected state, never a failed batch.
    moved = ((report.get("routed") or 0) or (report.get("pushed") or 0)
             or (report.get("held_review") or 0) or (report.get("held_fact_expired") or 0))
    every_campaign_failed = bool(campaigns) and not any(c.get("ok") for c in campaigns.values())
    hard_stop = every_campaign_failed or (bool(lead_failures) and not moved)

    def _detail(cid: str, c: dict) -> str:
        return f"  - {c.get('name') or cid} ({cid}): " + "; ".join(c.get("failures") or [])

    # Sales hook x magnet (F15.11): a read-back pause that failed leaves a
    # lead live with text Luka did not approve. Always a non-zero exit.
    pause_failed = (report.get("per_lead") or {}).get("pause_failed") or []
    for f in pause_failed:
        lines.append(f"!!! PER-LEAD pause FAILED for {f.get('email')}: {f.get('why')}")

    if hard_stop:
        lines.append(f"PRE-FLIGHT FAILED: {n_campaign} campaign problem(s), "
                     f"{len(lead_failures)} lead failure(s); see report.preflight")
        lines.extend(_detail(cid, c) for cid, c in failed)
    else:
        if failed:
            names = ", ".join(f"{c.get('name') or cid}" for cid, c in failed)
            lines.append(f"PRE-FLIGHT: {n_campaign} campaign problem(s) routed around: {names}")
            lines.extend(_detail(cid, c) for cid, c in failed)
        if lead_failures:
            lines.append(f"PRE-FLIGHT: {len(lead_failures)} lead(s) held, "
                         f"{moved} routed; see report.preflight")
    return (1 if unbalanced or hard_stop or pause_failed else 0), lines


def per_lead_lines(report: dict, *, apply: bool) -> list[str]:
    """The per-lead summary main() prints last, so a DRY_ONLY gate's tail
    shows it (F15.1, F15.11): the push summary, the gate line and the
    paused count, then one `!!!` line per failed pause. Nothing when the
    run had no per-lead campaign and no per-lead hold."""
    pl = report.get("per_lead") or {}
    held = pl.get("held") or {}
    sends = pl.get("sends") or []
    if not (pl.get("campaigns") or held or sends or pl.get("paused") or pl.get("pause_failed")):
        return []
    verb = "pushed" if apply else "would push"
    n = len(sends)
    h = lambda code: held.get(code, 0)      # noqa: E731
    lines = [
        f"PER-LEAD {n} {verb} · held review {h('push:review_pending')} · "
        f"invalid {h('push:per_lead_invalid')} · magnet repeat {h('push:magnet_already_sent')}",
        f"PER-LEAD {n} {verb} · rejected {h('push:review_rejected')} · "
        f"invalid {h('push:per_lead_invalid')} · magnet repeat {h('push:magnet_already_sent')} · "
        f"stale {h('push:per_lead_stale')} · campaign_retired {h('push:campaign_retired')}",
        f"PER-LEAD paused {len(pl.get('paused') or [])}",
    ]
    for p in pl.get("paused") or []:
        lines.append(f"  paused {p.get('email')} · {p.get('field')}")
    for f in pl.get("pause_failed") or []:
        lines.append(f"!!! PER-LEAD read-back mismatch on {f.get('field')} for {f.get('email')} "
                     f"in {f.get('campaign')} and the pause FAILED ({f.get('why')}): the lead may "
                     f"send unapproved text; no further per-lead lead was pushed")
    return lines


def main(argv: list[str] | None = None) -> int:
    """Local mirror of the two Lambda routes, for testing without a deploy.

        python3 -m tools.ingest.dispatch prepare
        python3 -m tools.ingest.dispatch execute routing.json          # dry run
        python3 -m tools.ingest.dispatch execute routing.json --apply
        python3 -m tools.ingest.dispatch execute routing.json --apply --max-push 10
        python3 -m tools.ingest.dispatch execute routing.json --scope queue   # whole-queue read
        python3 -m tools.ingest.dispatch execute routing.json --batch B --label B-dispatch --apply

    `--batch B` names the batch (dispatch.sh, round_dispatch and the canary
    command always pass it). Before Attio is built: an archived batch is
    refused (`REFUSED: <B> is archived (<reason>); nothing read or sent`,
    exit 2); a routing with per-lead picks needs `--batch` (`REFUSED:
    routing has per-lead picks: pass --batch`) and a complete applied review
    report for it (F23.11), else exit 2.
    """
    import argparse
    p = argparse.ArgumentParser(prog="dispatch", description=main.__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepare")
    ex = sub.add_parser("execute")
    ex.add_argument("routing", help="JSON file: {segment key: [instantly campaign ids]}")
    ex.add_argument("--apply", action="store_true",
                    help="actually enroll, push, and dequeue (default: dry run)")
    ex.add_argument("--label", default="dispatch",
                    help="run report label (default: dispatch)")
    ex.add_argument("--planner-run", dest="planner_run", default=None,
                    help="planner run id; calls tools.planner.writeback after a successful execute")
    ex.add_argument("--max-push", dest="max_push", type=int, default=None,
                    help="cap on how many routable people proceed to the push stage this "
                         "run (default: no cap); the rest stop dispatch:pilot_cap and are "
                         "picked up by the next run")
    # The default comes from DISPATCH_SCOPE when set, so the off switch
    # reaches the shared scripts (dispatch.sh, round_dispatch.py) that call
    # this without the flag.
    ex.add_argument("--batch", default=None,
                    help="the batch label (archive refusal, the per-lead stale rule, the "
                         "review report the per-lead path reads)")
    ex.add_argument("--scope", choices=SCOPES,
                    default=os.environ.get("DISPATCH_SCOPE") or "batch",
                    help="batch (default): load only the routing's `people` from the queue; "
                         "queue: load the whole queue (the pre-2026-10-16 read). "
                         "Default from DISPATCH_SCOPE when set")
    args = p.parse_args(argv)

    apply = getattr(args, "apply", False)
    routing = None
    batch = getattr(args, "batch", None)
    if args.cmd == "execute":
        # Sales hook x magnet (F15, F23.11, F24.1): every refusal here runs
        # before Attio is built or Smartlead is read.
        with open(args.routing) as f:
            routing = json.load(f)
        if batch:
            refusal = sales_send.archive_refusal([batch])
            if refusal:
                print(refusal)
                return 2
        if sales_send.routing_has_per_lead(routing):
            if not batch:
                print("REFUSED: routing has per-lead picks: pass --batch")
                return 2
            _, _, problem = sales_send.review_report(batch)
            if problem:
                print(sales_send.REVIEW_REFUSAL.format(batch=batch))
                return 2
    # `SENDING_PROVIDER` has to reach this, the real entry point the
    # planner's nightly loop and the documented CLI command both drive, the
    # same way it reaches the Lambda's `sending_provider.get()` call — a
    # hardcoded `Instantly(...)` here is exactly the bug that made the
    # switch inert. The default ("instantly") case still constructs through
    # this module's own `Instantly` name rather than the factory, because
    # that name is the seam every existing `_swap(dispatch, Instantly=...)`
    # test double patches (`sending_provider.get()` imports a fresh
    # `InstantlyProvider` a monkeypatch here would never reach); any OTHER
    # resolved name goes through the shared factory, so a real switch is
    # never silently ignored.
    _chosen = sending_provider.resolved_name()
    send_provider = (Instantly(dry_run=not apply) if _chosen == "instantly"
                     else sending_provider.get(dry_run=not apply, name=_chosen))
    d = Dispatcher(Attio(dry_run=not apply), send_provider)
    if args.cmd == "prepare":
        print(json.dumps(d.prepare(progress=lambda m: print(f"  [{m}]", flush=True)),
                         indent=1))
    else:
        execute_kwargs = {"progress": lambda m: print(f"  [{m}]", flush=True),
                          "label": getattr(args, "label", "dispatch")}
        # Omitted entirely, not passed as None, when --planner-run wasn't
        # given — keeps `execute()` callable exactly as before for anyone
        # (including a test double) built before this flag existed.
        planner_run = getattr(args, "planner_run", None)
        if planner_run:
            execute_kwargs["planner_run"] = planner_run
        max_push = getattr(args, "max_push", None)
        if max_push is not None:
            execute_kwargs["max_push"] = max_push
        # Same "omitted when default" rule: `execute`'s own default is
        # "batch", so only the off switch is passed.
        scope = getattr(args, "scope", "batch")
        if scope != "batch":
            execute_kwargs["scope"] = scope
        if batch:
            execute_kwargs["batch"] = batch
        report = d.execute(routing, **execute_kwargs)
        print(json.dumps(report, indent=1))
        if not apply:
            print(f"\nDRY RUN — {d.attio.writes_skipped} Attio writes and "
                  f"{d.instantly.pushes_skipped} "
                  f"{getattr(d.instantly, 'name', 'instantly').capitalize()} pushes suppressed. "
                  f"Re-run with --apply to commit.")
        for line in per_lead_lines(report, apply=apply):
            print(line)
        code, lines = verdict(report)
        for line in lines:
            print(line, file=sys.stderr)
        return code
    return 0


if __name__ == "__main__":
    import sys
    from tools import observe  # code failures -> Better Stack (2026-10-19)
    sys.exit(observe.run(main, tool='ingest.dispatch'))
