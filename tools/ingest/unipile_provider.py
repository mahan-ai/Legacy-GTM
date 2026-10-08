"""
`UnipileProvider` — WPU9's provider-facade unit. The `SendingProvider`
surface (`tools/ingest/provider.py`) against Nairon's OWN LinkedIn engine
(`tools/linkedin/`, Convex-hosted, built on Unipile), reached only through
the facade's ten HTTP routes implemented by unit 1's
`tools/linkedin/engine_client.py` — never a direct Unipile call, and never
a Convex deploy key (the facade credential is the shared `x-engine-key`
secret alone; a deploy key is full-access admin and must never reach the
Python runtime).

THE FACADE ADAPTS THE ENGINE TO OUR VOCABULARY, NEVER THE OTHER WAY ROUND —
the same rule `provider.py`'s own module docstring states for every
provider:

- `Campaign.status` is always one of `provider.STATUSES`. `to_campaign`
  reads the engine's own already-normalised `status` field and validates
  it against `STATUSES`; anything else becomes `"unknown"`, never a vendor
  (or engine-internal) word passed through blind.
- `Step.delay_after_days` is ALWAYS days to wait AFTER a step, last step 0.
  Unlike Smartlead (whose `delay_in_days` counts the OTHER way and needs an
  inversion on both read and write — `smartlead.py`'s own module docstring,
  and the `[0,3,5]` vs `[3,5,0]` bug that double-sent two live campaigns in
  September), **the engine already stores `delayAfterDays` under OUR OWN
  semantics** — it is this repo's own schema, not a vendor's — so this is a
  straight, uninverted copy in both directions. This comment exists
  because a future reader, having just read `smartlead.py`'s inversion,
  will go looking for the equivalent trap here and should find this
  sentence instead: there isn't one, on purpose.

THE CONTRACT WITH `tools/linkedin/engine_client` (unit 1 of this same
package). Confirmed directly against the real, landed
`tools/linkedin/engine_client.py` and its own `test_engine_client.py` —
not guessed:

    class EngineClient:
        def __init__(self, base_url=None, api_key=None, *, timeout=20, dry_run=True, opener=None, logger=None): ...
        def get_campaign(self, campaign_id: str) -> dict | None: ...        # None on 404
        def list_campaigns(self) -> dict: ...                               # {'campaigns': [...], 'asOf': ...}
        def put_campaign(self, campaign_id: str, row: dict) -> dict: ...    # PUT /campaigns/{id}
        def activate_campaign(self, campaign_id, *, live, by, reason) -> dict: ...  # {'changed': bool, 'campaign': {...}}
        def submit_order(self, order: dict, *, attempts=3) -> dict: ...     # POST /orders, retried on the
                                                                              # same orderKey; raises
                                                                              # EngineRejected/EngineConflict/
                                                                              # EngineAuthError (definite) or
                                                                              # EngineUnknown (still uncertain
                                                                              # after every attempt)
        def holding(self, person_ids: list[str]) -> dict[str, set[str]]: ...  # GET /orders/holding
        def cancel_order(self, *, code, by, order_key=None,
                         enrollment_id=None, detail="") -> dict: ...          # POST /orders/cancel
        def report_daily(self, date: str | None = None) -> dict: ...         # GET /report/daily
        def push_suppression(self, verdicts: list[dict], *, as_of: int) -> dict: ...  # POST /suppression

    class EngineError(RuntimeError): ...
    class EngineUnknown(EngineError): ...    # HELD — never a rollback (F8)
    class EngineRejected(EngineError): ...   # a DEFINITE rejection — may roll back
    class EngineConflict(EngineRejected): ...   # 409, orderKey reused with different content
    class EngineAuthError(EngineRejected): ...  # 401/403, the facade key was refused
    CANCEL_CODES: tuple[str, ...]
    def body_hash(text: str) -> str: ...                 # FNV-1a/32 over UTF-16 units, NOT sha256
    def order_key(campaign_id, person_id, seat_id, body_hashes) -> str: ...
    def order_immutable_hash(campaign_id, person_id, seat_id, body_hashes) -> str: ...

`__init__` still imports this module LAZILY, inside its own build step
(never at this file's top level) — the exact cycle-avoidance shape
`provider.py`'s `_instantly`/`_smartlead`/`_unipile` factory functions
already use for their own sibling provider modules — so this
file stays importable, and every test that injects a fake `client=` never
triggers the import at all, whether or not `tools/linkedin/engine_client`
happens to be present in a given checkout. `_engine_client_module()` below
is that one seam. The three pure order-key helpers
(`body_hash`/`order_key`/`order_immutable_hash`) delegate to the real
`engine_client` module through the same seam and fall back to a LOCAL
copy of a DIFFERENT (sha256-based) algorithm only when it is entirely
absent — that fallback exists purely so this file never hard-crashes at
import time if `engine_client.py` is ever missing from a checkout; it
must never actually run once `engine_client.py` is present, since its
hash values differ from the real FNV-1a based ones and would desync
`orderKey`/`orderImmutableHash` from what a `submit_order` retry (or
Convex's own idempotency check) expects.

**Cross-unit field-name check, now CONFIRMED (was an open issue at first
write, resolved by re-reading the landed file):** `_build_order`'s
emitted field names were checked directly against the real, landed
`tools/linkedin/convex/orders.ts`'s `orderValidator` — every field this
module emits (`campaignId`, `personId`, `seatId`, `attioRecordId`,
`publicIdentifier`, `profileUrl`, `steps: [{stepId, text, bodyHash}]`,
`noteRequiresHook`, `variantIndex`, `recipientTimezone`,
`recipientTzSource` (`"state"` | `"default"`, matching exactly),
`recipientState` (optional), `campaignWindow: {startLocal, endLocal,
days, source}`, `orderKey`, `orderImmutableHash`, `orderedAt`) matches
`orderValidator` verbatim, field for field. No drift found; nothing here
needs re-guessing. A second, smaller open point remains genuinely open:
`report_daily()`'s response shape (its Convex handler, `internal.report.
daily`, is WPU10's to fill in) — `analytics()` below reads defensively
rather than assuming a key name; confirm the real key once WPU10 lands.

`add_lead`/`add_leads` never convert an `EngineRejected`/`EngineUnknown`
into the other, and never swallow either — a lost response after a
committed enrollment must stay HELD (F8), never rolled back to "Never
sent" just because this module guessed at the outcome.

Imports only the standard library plus `.provider` at module level — never
`tools.linkedin.engine_client` (lazy import only, see the module
docstring's contract section above) and never
`tools.ingest.attio` (the `attio` constructor argument is a plain
duck-typed object carrying `resolve_by(obj, attribute, value)`; importing
the real class here would be an unnecessary coupling for a facade that
uses exactly one of its methods).
"""
from __future__ import annotations

import hashlib
import os
import time
from dataclasses import replace

from .provider import (
    Account,
    Campaign,
    CampaignConfig,
    Event,
    ProviderError,
    SEND_EVENTS,
    Schedule,
    STATUSES,
    Step,
    Variant,
)

# ══════════════════════════════════════════════════════════════════ constants

# The Campaigns tab's LinkedIn people object never carries an email attribute
# on the engine side (G6: the engine stores no email address at all) — every
# email->personId translation in this module goes through Attio, on this one
# object.
PEOPLE = "people"

# `set_sequence`'s four wire step ids, in order — never renamed, never
# reordered; a caller's `steps` list is zipped against this tuple positionally.
SEQUENCE_STEP_IDS: tuple[str, ...] = ("invite", "m1", "m2", "m3")

# Every field `lead["engine"]` must carry for `_build_order` to emit a valid
# order — see the ORDER BUILD section of this unit's instructions. A missing
# one is a `ProviderError`, never a guessed default (a timezone, a seat, or
# step text guessed here is exactly what this rule forbids).
# `attio_record_id`, `public_identifier` and `campaign_window` joined this
# list in the WPU9 review fix (finding: the order body dispatch built did
# not satisfy `orderValidator`) — `http.ts`'s `parseOrderInput` requires
# `attioRecordId`/`publicIdentifier`/`campaignWindow` on EVERY order,
# unconditionally, never an optional field a caller can omit. A missing
# `public_identifier` is real and not hypothetical: `dispatch.
# engine_order_facts` derives it from the person's LinkedIn URL, which is
# `None` whenever that URL doesn't match `/in/<slug>` — this now raises
# HERE, before any network call, rather than shipping a 400 the engine
# would have refused anyway.
_REQUIRED_ENGINE_FIELDS: tuple[str, ...] = (
    "person_id", "profile_url", "seat_id",
    "recipient_timezone", "recipient_tz_source", "steps",
    "attio_record_id", "public_identifier", "campaign_window",
)

# Unipile's own transition names -> the eight-name `provider.SEND_EVENTS`
# tuple. `invite_sent`, `accepted`, `m1_sent` and every other engine-internal
# transition not listed here are DELIBERATELY unmapped and return `None` —
# see `to_event`'s own docstring. `email_sent`/`email_bounced` never appear
# on the right-hand side anywhere in this map: no LinkedIn transition is ever
# reported as a Bounced outcome, and no LinkedIn touch ever bumps an
# `emails_sent` counter.
UNIPILE_EVENT_MAP: dict[str, str] = {
    "replied": "reply_received",
    "reply_received": "reply_received",
    "unsubscribed": "lead_unsubscribed",
    "interested": "lead_interested",
    "not_interested": "lead_not_interested",
    "meeting_booked": "lead_meeting_booked",
    "completed_no_reply": "campaign_completed",
    "withdrawn": "campaign_completed",
    "unreachable": "campaign_completed",
}

# The two engine event names that carry an explicit interest verdict.
_INTEREST_BY_EVENT: dict[str, str] = {
    "interested": "Interested",
    "not_interested": "Not interested",
}

assert set(UNIPILE_EVENT_MAP.values()) <= set(SEND_EVENTS)
assert "email_sent" not in UNIPILE_EVENT_MAP.values()
assert "email_bounced" not in UNIPILE_EVENT_MAP.values()


# ══════════════════════════════════════════════ the engine_client seam (lazy)

_ENGINE_CLIENT_MODULE = None
_ENGINE_CLIENT_IMPORT_TRIED = False


def _engine_client_module():
    """Lazy, cached import of `tools.linkedin.engine_client` (unit 1).
    Returns the real module once it exists on disk; returns `None` forever
    after the FIRST failed attempt (never retried per call — a module that
    doesn't exist at process start won't appear mid-run) so every caller
    below can cheaply ask "is unit 1 here yet?" without repeating the
    `ImportError` cost. Never imported at this module's top level, and
    never at `provider.py`'s module level either (`provider._unipile`'s own
    lazy import of THIS module is the outer half of that same rule) — the
    two-way cycle this avoids: `engine_client.py`, once it exists, may
    itself want to import shared vocabulary, and `unipile_provider.py`
    must stay importable (for `provider.py`'s factory, and for every test
    that only ever injects a fake `client=`) whether or not unit 1 has
    landed in a given checkout."""
    global _ENGINE_CLIENT_MODULE, _ENGINE_CLIENT_IMPORT_TRIED
    if _ENGINE_CLIENT_MODULE is not None:
        return _ENGINE_CLIENT_MODULE
    if _ENGINE_CLIENT_IMPORT_TRIED:
        return None
    _ENGINE_CLIENT_IMPORT_TRIED = True
    try:
        from tools.linkedin import engine_client as _mod
    except ImportError:
        return None
    _ENGINE_CLIENT_MODULE = _mod
    return _mod


def body_hash(text: str) -> str:
    """PURE. Delegates to `engine_client.body_hash` the moment unit 1
    exists; see the module docstring's contract section for the fallback's
    status. The fallback itself: the sha256 hex digest of the UTF-8 text —
    deterministic, so a retried submission with unchanged copy reproduces
    the identical hash and therefore the identical `orderKey`."""
    mod = _engine_client_module()
    if mod is not None and hasattr(mod, "body_hash"):
        return mod.body_hash(text)
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def order_key(campaign_id: str, person_id: str, seat_id: str, body_hashes) -> str:
    """PURE. Delegates to `engine_client.order_key` once it exists; see
    the module docstring's contract section. Fallback: sha256 over
    `campaignId|personId|seatId|` plus
    every body hash in step order, joined by `|` — deterministic and
    order-sensitive, so two orders differing only in which step carries
    which text never collide."""
    mod = _engine_client_module()
    if mod is not None and hasattr(mod, "order_key"):
        return mod.order_key(campaign_id, person_id, seat_id, body_hashes)
    payload = "|".join([str(campaign_id), str(person_id), str(seat_id),
                        *[str(h) for h in body_hashes]])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def order_immutable_hash(campaign_id: str, person_id: str, seat_id: str, body_hashes) -> str:
    """PURE. Delegates to `engine_client.order_immutable_hash` once it
    exists; see the module docstring's contract section. Fallback: the
    same inputs as `order_key`,
    under a distinct salt (`"immutable"`) so the two hashes never
    coincide — `orders.create`'s 409-on-reuse-with-different-content check
    (F8) compares THIS hash against what a given `orderKey` first recorded,
    so it must differ from `orderKey` itself or every first submission
    would trivially "match itself" without proving anything."""
    mod = _engine_client_module()
    if mod is not None and hasattr(mod, "order_immutable_hash"):
        return mod.order_immutable_hash(campaign_id, person_id, seat_id, body_hashes)
    payload = "|".join(["immutable", str(campaign_id), str(person_id), str(seat_id),
                        *[str(h) for h in body_hashes]])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# ══════════════════════════════════════════════════════════════ pure functions

def _seat_first_name(seat_id: str) -> str | None:
    """PURE. Derives a human first name from the seat id's own slug — the
    ONLY name-shaped fact Unipile's wire carries for a seat at all. Neither
    `GET /campaigns` (`orders.ts`'s `campaignWithCapacityValidator`) nor
    `seatCapacity` (`canPace`/`reason`/`drawnCapToday`/`slotsOpenToday`/
    `pendingInvites`, confirmed against `orders.ts`'s own validator) ever
    returns an owner name — so before this existed `Account.from_name` was
    ALWAYS `None`, which meant `preflight.judge_campaign`'s own
    `sender_first_name` (preflight.py, WPU9) could never resolve either,
    and every LinkedIn lead stopped `preflight:missing_variable` before an
    order was ever built (review finding, WPU9).

    Every real seat id in this repo IS a first-name-led slug —
    `mahan-throwaway` (Mahan's own throwaway seat — this repo's history
    names him by that seat id directly, e.g.
    `context/process/goal-prompt-linkedin-engine-2026-09-18.md`) and
    `luka-daily-driver` — so the first hyphen-separated token, title-cased,
    is the evidence this function goes on; nothing here is invented for a
    seat id that doesn't follow the convention (a seat id with no `-` at
    all still yields its own text, title-cased, rather than `None` — still
    the best available reading, never blank).

    OPEN ISSUE for Luka: if a future seat is ever named for a role rather
    than a person (a shared/team seat, say), this derives the wrong word —
    there is no seat-owner field on the wire this module could check
    instead. Flagged rather than guessed further; the seat-naming
    convention itself is not this unit's file to change."""
    first = str(seat_id or "").split("-", 1)[0].strip()
    return first.capitalize() if first else None


def _attach_copy(campaign: Campaign, specs: dict) -> Campaign:
    """Merges the approved LinkedIn copy doc's own message bodies onto an
    engine-sourced `Campaign`'s steps, keyed by the campaign's own `name`
    — the doc's `## ` heading IS the campaign name
    (`copy_doc.LinkedInSpec.name`'s own docstring), and
    the copy doc's headings (`copy_doc.LINKEDIN_COPY_DOC`,
    `context/strategy/linkedin-copy-2026-10.md` since 2026-10-08) match
    the engine's own campaign names verbatim (e.g.
    `li/sales/L4/luka/no-note`; the 2026-09-16 doc's
    `li/sales/L3/Ops/no-note` was confirmed against
    `fixtures/unipile/campaigns.json`).

    This exists because the engine's own campaign doc carries NO body text
    at all — `orders.ts`'s `campaignStepInputValidator` is
    `{stepId, delayAfterDays}`, nothing else — by design: Python decides
    who is contacted and what the words are, the engine only ever receives
    an already-rendered string per order (`render_linkedin.py`'s own "WHY
    PYTHON, WHY HERE" docstring). `to_campaign` therefore always builds
    `variants=()` (PURE, engine-dict-only, unchanged by this function);
    without this step every rendered order shipped empty invitation notes
    and empty messages, silently, ok=True (review finding, WPU9).

    The ENGINE stays the only source of cadence — `delay_after_days` and
    the step COUNT are never touched here, only `variants` is filled in,
    matched by position (the doc's Request is step 0/`invite`, Message 1
    is step 1/`m1`, and so on). No matching spec — `specs` empty because no
    copy source was wired (`UnipileProvider.linkedin_copy` defaults to
    `{}`), or this campaign's `name` isn't in it — leaves `variants` exactly
    as `to_campaign` built them: empty, never a guess at what the words
    might be."""
    spec = (specs or {}).get(campaign.name)
    if spec is None:
        return campaign
    messages = getattr(spec, "messages", None) or ()
    steps = tuple(
        Step(
            delay_after_days=step.delay_after_days,
            variants=tuple(
                Variant(body=b)
                for b in (getattr(messages[i], "bodies", None) or (getattr(messages[i], "body", ""),))
            ) if i < len(messages) else step.variants,
        )
        for i, step in enumerate(campaign.steps)
    )
    return replace(campaign, steps=steps)


def to_campaign(raw: dict) -> Campaign:
    """PURE. The engine's own `GET /campaigns/{id}` (or one row of
    `GET /campaigns`) shape -> our `Campaign`. `status` is validated
    against `STATUSES`; anything else — including a raw engine/Convex
    status word this module doesn't recognise — becomes `"unknown"`,
    never passed through as a guess. `steps` is a straight, UNCONVERTED
    copy of `delayAfterDays` (see the module docstring's "THE FACADE
    ADAPTS..." section for why there is no inversion here, unlike
    Smartlead). `senders` carries the campaign's own `seatId` verbatim —
    LinkedIn has exactly one seat per campaign (WPL3's "dedicated seats"
    decision, `context/process/decisions.md` 2026-09-17), never a pool.
    The `seatCapacity` block rides untouched on `Campaign.raw` — pre-flight
    reads it there directly, never through a field this dataclass would
    have to grow. A blank `sendWindow` is not defaulted HERE: the engine
    itself resolves a blank campaign window to recipient-local 09:00-17:00
    weekdays with `source: "default"` before this function ever sees it
    (PRD F5/G1) — `to_campaign` only ever copies whatever the engine
    already resolved, straight through onto `Schedule.raw`."""
    status = raw.get("status")
    if status not in STATUSES:
        status = "unknown"
    send_window = raw.get("sendWindow") or {}
    schedule = Schedule(
        timezone=None,
        days=tuple(send_window.get("days") or ()),
        start=send_window.get("startLocal"),
        end=send_window.get("endLocal"),
        raw=send_window,
    )
    steps = tuple(
        Step(delay_after_days=s["delayAfterDays"], variants=())
        for s in (raw.get("steps") or [])
    )
    seat_id = raw.get("seatId")
    return Campaign(
        id=raw["campaignId"],
        name=raw.get("name"),
        status=status,
        steps=steps,
        senders=(seat_id,),
        text_only=True,
        link_tracking=False,
        open_tracking=False,
        schedule=schedule,
        raw=raw,
    )


def _unwrap_campaign_upsert(cid: str, raw: dict) -> tuple[dict, bool]:
    """PURE. `PUT /campaigns/{id}` (a live, non-dry write) answers
    `{campaign: <full doc>, changed: bool}` (`orders.campaignUpsert`'s own
    `returns` validator, tools/linkedin/convex/orders.ts:660) — never the
    bare campaign doc `to_campaign` reads. `EngineClient.put_campaign`'s
    OWN dry-run short-circuit (tools/linkedin/engine_client.py) answers a
    THIRD shape instead, `{"dryRun": True, "campaignId": cid}` — no
    envelope, since a dry write never reaches the real route at all — and
    that shape passes through here unchanged rather than being treated as
    malformed. Every `put_campaign` caller in this class unwraps through
    this one function rather than reading `raw["campaignId"]` directly
    (review finding, WPU9: that used to raise `KeyError` on every real,
    non-dry write, and made a successful rename permanently report
    `{'changed': False}`)."""
    if not isinstance(raw, dict):
        raise ProviderError(
            f"unipile_provider: PUT /campaigns/{cid} returned a non-dict "
            f"response: {raw!r}"
        )
    if raw.get("dryRun"):
        return raw, False
    if "campaign" in raw and isinstance(raw["campaign"], dict):
        return raw["campaign"], bool(raw.get("changed"))
    raise ProviderError(
        f"unipile_provider: PUT /campaigns/{cid} returned an unexpected "
        f"shape (expected {{'campaign', 'changed'}}, or a dry-run stub): "
        f"{raw!r}"
    )


def to_event(payload: dict, headers: dict | None = None) -> Event | None:
    """PURE. The engine's own transition name (case-insensitive) ->
    `provider.SEND_EVENTS`, via `UNIPILE_EVENT_MAP`. `invite_sent`,
    `accepted`, `m1_sent` and every other engine-internal transition not
    listed in `UNIPILE_EVENT_MAP` are DELIBERATELY unmapped — they are
    real engine facts, but none of them is a fact `provider.SEND_EVENTS`
    has a word for, and guessing one (e.g. treating `accepted` as some
    kind of reply) would be exactly the invented-vocabulary bug this
    file's whole design exists to prevent. `email_sent`/`email_bounced`
    can never be produced by this function (see the module-level `assert`s
    on `UNIPILE_EVENT_MAP` right after it's defined) — no LinkedIn
    transition is ever reported as a Bounced outcome, and no LinkedIn
    touch ever bumps an `emails_sent` counter. `email` is always `None`:
    the engine stores no email address (G6) — a caller that needs the
    email resolves the carried `person_id`/`personId` against Attio
    itself, the same direction every other email<->personId translation
    in this module runs."""
    name = str(payload.get("transition") or payload.get("event") or "").strip().lower()
    our_name = UNIPILE_EVENT_MAP.get(name)
    if our_name is None:
        return None
    campaign_id = payload.get("campaignId") or payload.get("campaign_id")
    event_id = payload.get("eventId") or payload.get("id")
    return Event(
        name=our_name,
        email=None,
        campaign_id=str(campaign_id) if campaign_id is not None else None,
        event_id=event_id,
        interest=_INTEREST_BY_EVENT.get(name),
        raw=payload,
    )


def _build_order(cid: str, lead: dict) -> dict:
    """PURE (aside from `orderedAt`'s wall-clock read, which is the one
    genuinely time-dependent field an order carries). Builds the exact
    order json `add_lead`/`add_leads` hand to `client.submit_order` — see
    the module docstring's ORDER BUILD section, and its OPEN ISSUE for the
    one thing about the emitted field names this unit could not confirm.

    `lead["engine"]` is the nested contract dispatch already builds for
    `channel="LinkedIn"`. Every field in `_REQUIRED_ENGINE_FIELDS` is
    required; a missing one raises `ProviderError` naming it — this
    function NEVER defaults a timezone, a seat, or a step's text. Each
    step's `bodyHash` is `body_hash(step["text"])`; `orderKey` and
    `orderImmutableHash` are computed once, over the campaign id, person
    id, seat id and the full ordered list of body hashes, so a retry of
    the exact same rendered copy reproduces the identical key (F8) and a
    genuinely different rendering (a copy change, a different variant)
    never collides with an old key."""
    engine = lead.get("engine") or {}
    for field in _REQUIRED_ENGINE_FIELDS:
        value = engine.get(field)
        if value in (None, "", [], ()):
            raise ProviderError(
                f"unipile order build: lead['engine'][{field!r}] is required "
                f"and missing — never defaulted here"
            )
    steps_in = engine["steps"]
    if not isinstance(steps_in, (list, tuple)) or not steps_in:
        raise ProviderError(
            "unipile order build: lead['engine']['steps'] must be a non-empty list"
        )

    body_hashes: list[str] = []
    steps_out: list[dict] = []
    for step in steps_in:
        step_id = step.get("step_id")
        text = step.get("text")
        if not step_id or text is None:
            raise ProviderError(
                "unipile order build: every entry in lead['engine']['steps'] "
                "needs a 'step_id' and a 'text'"
            )
        h = body_hash(text)
        body_hashes.append(h)
        steps_out.append({"stepId": step_id, "text": text, "bodyHash": h})

    person_id = engine["person_id"]
    seat_id = engine["seat_id"]
    order = {
        "campaignId": cid,
        "personId": person_id,
        "seatId": seat_id,
        "profileUrl": engine["profile_url"],
        # These three are REQUIRED by `orderValidator`/`parseOrderInput`
        # (tools/linkedin/convex/http.ts, orders.ts) on every order, never
        # optional — `_REQUIRED_ENGINE_FIELDS` above already raised if any
        # of them came back missing, so they are always real values here,
        # unconditionally on the wire (review finding, WPU9: these three
        # used to be emitted only "if not None", and a genuinely missing
        # `public_identifier` — a LinkedIn URL that doesn't match `/in/
        # <slug>` — silently built an order the engine would 400 anyway).
        "attioRecordId": engine["attio_record_id"],
        "publicIdentifier": engine["public_identifier"],
        "campaignWindow": engine["campaign_window"],
        # Always set by `dispatch.engine_order_facts` (0/False are real,
        # non-missing values, never "absent") — unconditional too, not
        # gated behind an `is not None` check that would already have let
        # a real 0/False through anyway.
        "variantIndex": engine.get("variant_index", 0),
        "noteRequiresHook": bool(engine.get("note_requires_hook")),
        "recipientTimezone": engine["recipient_timezone"],
        "recipientTzSource": engine["recipient_tz_source"],
        "steps": steps_out,
        "orderKey": order_key(cid, person_id, seat_id, body_hashes),
        "orderImmutableHash": order_immutable_hash(cid, person_id, seat_id, body_hashes),
        "orderedAt": int(time.time() * 1000),
    }
    # `recipientState` is the one genuinely OPTIONAL field on the wire
    # (`parseOrderInput`: checked only `!== undefined`) — a non-US or
    # unknown-country person carries no state at all (round two F2), and
    # that is a real, valid order, not a missing fact.
    if engine.get("recipient_state") is not None:
        order["recipientState"] = engine["recipient_state"]
    return order


# ══════════════════════════════════════════════════════════════ the provider

class UnipileProvider:
    """The `SendingProvider` surface (`tools/ingest/provider.SendingProvider`)
    against Nairon's own LinkedIn engine. See the module docstring for the
    engine_client contract this class depends on, and the open issue
    flagged there.

    `client` is the `EngineClient` injection seam — every test in
    `test_provider.py` injects a fake; production code (the ONLY caller
    that ever leaves `client` unset) builds a real one lazily inside
    `__init__`, never at import time. `attio` is used for exactly one
    thing: translating an email address to an Attio person record id,
    because the engine itself stores no email address at all (G6) — never
    for anything else, and never required (a `campaigns_holding`/
    `pause_lead`/`unsubscribe_lead` call with no `attio` configured
    degrades to "cannot resolve, no entry / False", logged, never a
    guess). `linkedin_copy` is the same shape (`dict[str, LinkedInSpec]`)
    `copy_doc.parse_linkedin()`/`parse_linkedin_lenient()` return — it is
    the ONLY source of a step's rendered body text (the engine's own
    campaign doc stores none, see `_attach_copy`'s docstring), injected the
    same way `attio` is rather than read off disk here: this class never
    imports `copy_doc` or knows a file path, and defaults to `{}` (no copy
    source wired) rather than reading a real file at import/construction
    time — a caller that wants real copy loads it once and passes it in,
    exactly the seam `Dispatcher._ensure_linkedin_provider` uses."""

    name = "unipile"

    def __init__(self, dry_run: bool = True, *, api_key: str | None = None,
                base_url: str | None = None, client=None, attio=None,
                logger=None, linkedin_copy: dict | None = None) -> None:
        self.dry_run = dry_run
        self.api_key = api_key if api_key is not None else os.environ.get("ENGINE_FACADE_KEY")
        self.attio = attio
        self.logger = logger
        self.linkedin_copy = linkedin_copy or {}
        self.pushes_skipped = 0
        self.reactivations = 0
        if client is not None:
            self.client = client
        else:
            # Only reached in real production use (every test injects a
            # fake `client=`) — see the module docstring's contract section.
            mod = _engine_client_module()
            if mod is None:
                raise ProviderError(
                    "unipile_provider: tools.linkedin.engine_client is not "
                    "available in this checkout — pass client= explicitly, "
                    "or wait for unit 1 to land"
                )
            self.client = mod.EngineClient(base_url, self.api_key, dry_run=dry_run)

    # ------------------------------------------------------------- campaigns

    def campaign(self, cid: str) -> Campaign | None:
        raw = self.client.get_campaign(cid)
        if raw is None:
            return None
        return _attach_copy(to_campaign(raw), self.linkedin_copy)

    def campaigns(self) -> list[Campaign]:
        # `list_campaigns()` returns `{'campaigns': [...], 'asOf': ...}`
        # (confirmed against engine_client.py's own test suite), never a
        # bare list — reading it directly here rather than assuming a
        # shape is what keeps this call in sync with the real client.
        result = self.client.list_campaigns() or {}
        rows = result.get("campaigns") or []
        return [_attach_copy(to_campaign(raw), self.linkedin_copy) for raw in rows]

    def create_campaign(self, name: str, config: CampaignConfig) -> Campaign:
        cfg = config or {}
        cid = cfg.get("campaign_id") or cfg.get("id")
        if not cid:
            raise ProviderError(
                "create_campaign: config must carry 'campaign_id' or 'id' — "
                "the engine's own campaign row is never invented here"
            )
        body = dict(cfg)
        body["name"] = name
        raw = self.client.put_campaign(cid, body)
        campaign_raw, _changed = _unwrap_campaign_upsert(cid, raw)
        return to_campaign(campaign_raw)

    def rename_campaign(self, cid: str, name: str) -> dict:
        # `changed` comes straight off the route's own answer now (review
        # finding, WPU9) — the old `raw.get("name") == name` compared the
        # WHOLE envelope, which carries no top-level `name` key at all, so
        # a successful rename always reported `{'changed': False}`.
        raw = self._put_campaign_merged(cid, {"name": name})
        _campaign_raw, changed = _unwrap_campaign_upsert(cid, raw)
        return {"changed": changed}

    def update_campaign(self, cid: str, patch: dict) -> dict:
        if "status" in patch:
            raise ValueError("status is never a key in update_campaign")
        raw = self._put_campaign_merged(cid, patch)
        campaign_raw, changed = _unwrap_campaign_upsert(cid, raw)
        return {"campaign": campaign_raw, "changed": changed}

    def _put_campaign_merged(self, cid: str, patch: dict) -> dict:
        """`PUT /campaigns/{id}` is a full-row upsert (`parseCampaignUpsertBody`,
        tools/linkedin/convex/http.ts:446-467) — it 400s `order:malformed`
        unless the body carries the WHOLE required shape (`name`, `channel`,
        `seatId`, `live`, `steps`, `variant`, `noteRequiresHook`,
        `updatedBy`), never a bare field-level patch. Every write in this
        class that means "change ONE thing about this campaign" (rename,
        resequence, reassign a seat) reads the campaign's own current full
        row first and merges the one changed field onto it — the same
        pattern `update_campaign` always used, now shared, so a future
        one-field write here can't reintroduce the partial-body bug (review
        finding, WPU9: `rename_campaign`/`set_sequence`/`assign_accounts`
        each posted a bare `{field: value}` body and 400'd on every real
        call; the Python tests never caught it because `_FakeEngineClient.
        put_campaign` used to accept any body and merge it, unlike the real
        handler)."""
        current = self.client.get_campaign(cid) or {}
        merged = {**current, **patch}
        return self.client.put_campaign(cid, merged)

    def activate(self, cid: str) -> None:
        """THE ONLY STATUS WRITE IN THE REPO. `client.activate_campaign` is
        called exactly once, here, and nowhere else in this class — see
        `test_unipile_activate_is_the_only_status_write` in
        `test_provider.py`, which asserts this mechanically against this
        function's own source. An unknown outcome (the client's own
        `{'changed': ...}` answer carrying anything other than a plain
        `False`) is resolved by the client re-reading the campaign, never
        by this method flipping the switch a second time — `reactivations`
        only counts an EXPLICIT `changed: False` answer, the same
        convention `SmartleadProvider.activate`'s pause-edit-resume
        recovery already uses for its own counter."""
        result = self.client.activate_campaign(
            cid, live=True, by="dispatch", reason="campaign live"
        )
        if isinstance(result, dict) and result.get("changed") is False:
            self.reactivations += 1

    # -------------------------------------------------------------- sequences

    def set_sequence(self, cid: str, steps: list[Step]) -> None:
        patch = {
            "steps": [
                {"stepId": step_id, "delayAfterDays": step.delay_after_days}
                for step_id, step in zip(SEQUENCE_STEP_IDS, steps)
            ]
        }
        self._put_campaign_merged(cid, patch)

    # --------------------------------------------------------------- accounts

    def accounts(self) -> dict[str, Account]:
        """One `Account` per distinct seat across `campaigns()`, keyed by
        the LOWERCASED seat id — the Protocol's key slot carries the seat
        id on LinkedIn, never an email address. `from_name` comes
        from `_seat_first_name` (the seat id's own slug — see that
        function's docstring for why there is nothing else on the wire to
        read it from) so `preflight.judge_campaign`'s `sender_first_name`
        can resolve at all; before this it was always `None` and every
        LinkedIn lead stopped `preflight:missing_variable` (review
        finding, WPU9)."""
        out: dict[str, Account] = {}
        for camp in self.campaigns():
            seat_id = camp.raw.get("seatId")
            if not seat_id:
                continue
            key = str(seat_id).lower()
            if key in out:
                continue
            cap = camp.raw.get("seatCapacity") or {}
            out[key] = Account(
                email=seat_id,
                from_name=_seat_first_name(seat_id),
                healthy=bool(cap.get("canPace")),
                daily_limit=cap.get("drawnCapToday") or 0,
                warmed=(cap.get("governState") == "active"),
                bcc=(),
                raw=cap,
            )
        return out

    def assign_accounts(self, cid: str, emails: list[str]) -> None:
        if len(emails) != 1:
            raise ValueError(
                "assign_accounts: LinkedIn takes exactly one seat per "
                "campaign — a lead never changes seat mid-sequence"
            )
        self._put_campaign_merged(cid, {"seatId": emails[0]})

    # ------------------------------------------------------------------ leads

    def add_lead(self, cid: str, lead: dict) -> bool:
        """`True` on created or existing. `EngineRejected`/`EngineUnknown`
        propagate UNCHANGED to the caller — this method never converts one
        into the other and never swallows either (F8: an unknown
        submission outcome must stay HELD, never silently treated as a
        rejection or a success).

        `_build_order` runs BEFORE the dry-run check, not after (review
        finding, WPU9) — it is PURE aside from `orderedAt`'s own
        wall-clock read, so building it costs no network call, and it is
        the only place `_REQUIRED_ENGINE_FIELDS` is enforced. A dry run
        that returned `True` without ever building the order proved
        nothing about whether the order was well-formed — a batch with a
        missing `public_identifier`/`campaign_window`/`recipient_timezone`/
        `seat_id` (or any other required field) reported `routed: N,
        failures: []` in dry run and then 400'd every one of those orders
        for real at apply time, exactly the gap decisions.md's "dry run is
        the only pre-go verification path" cannot afford."""
        order = _build_order(cid, lead)
        if self.dry_run:
            self.pushes_skipped += 1
            return True
        self.client.submit_order(order)
        return True

    def add_leads(self, cid: str, leads: list[dict]) -> list[bool]:
        """An EXTRA method beyond the Protocol floor. One HTTP request per
        order, in list order, short-circuiting the WHOLE batch on
        `EngineAuthError` (the facade key itself is bad — every remaining
        order would fail the identical way). A per-lead
        `EngineRejected`/`EngineUnknown` propagates with the batch index
        attached as `.lead_index` on the exception, so a caller can tell
        which lead in the list failed without re-deriving it.

        Classified via the lazily-imported `engine_client` module's OWN
        exception classes (`isinstance`, not a class-name string match) so
        `EngineConflict` — a real subclass of `EngineRejected`, raised on a
        409 — is correctly treated as a rejection here, index attached,
        exactly like its parent class. When `engine_client` cannot be
        imported at all (a checkout missing unit 1 entirely), every
        exception simply propagates unclassified — there is nothing to
        classify it against."""
        mod = _engine_client_module()
        auth_error = getattr(mod, "EngineAuthError", None) if mod is not None else None
        rejected = getattr(mod, "EngineRejected", None) if mod is not None else None
        unknown = getattr(mod, "EngineUnknown", None) if mod is not None else None

        results: list[bool] = []
        for i, lead in enumerate(leads):
            try:
                results.append(self.add_lead(cid, lead))
            except Exception as e:
                if auth_error is not None and isinstance(e, auth_error):
                    raise
                if (rejected is not None and isinstance(e, rejected)) or \
                   (unknown is not None and isinstance(e, unknown)):
                    e.lead_index = i
                raise
        return results

    def _person_id_for_email(self, email: str) -> str | None:
        """Email -> Attio person record id, against Attio FIRST (G6: the
        engine stores no email address at all). Returns `None` — never a
        guess — when `attio` isn't configured or the email resolves to no
        record."""
        if self.attio is None:
            if self.logger:
                self.logger(
                    f"unipile: no Attio client configured — cannot resolve "
                    f"{email!r} to a personId"
                )
            return None
        record = self.attio.resolve_by(PEOPLE, "email_addresses", (email or "").strip().lower())
        if record is None:
            return None
        return record["id"]["record_id"]

    def campaigns_holding(self, emails: list[str]) -> dict[str, set[str]]:
        """Resolves every email to a personId AGAINST ATTIO FIRST, then
        calls `client.holding(personIds)` ONCE for the whole batch and
        maps the answer back to email keys. An email with no Attio person
        yields NO entry — never a guess. Returns `{}` (logged) when
        `self.attio is None` — there is nothing to resolve against."""
        if self.attio is None:
            if self.logger:
                self.logger(
                    "unipile.campaigns_holding: no Attio client configured "
                    "— returning {} (the engine stores no email address, G6)"
                )
            return {}
        person_id_by_email: dict[str, str] = {}
        for email in emails:
            pid = self._person_id_for_email(email)
            if pid is not None:
                person_id_by_email[email] = pid
        if not person_id_by_email:
            return {}
        holding = self.client.holding(list(person_id_by_email.values()))
        out: dict[str, set[str]] = {}
        for email, pid in person_id_by_email.items():
            cids = holding.get(pid) or []
            if cids:
                out[email] = set(cids)
        return out

    def pause_lead(self, cid: str, email: str) -> bool:
        """Resolves email->personId, then `POST /orders/cancel` with
        `enrollment_id=f'{cid}#{personId}'` and code `'sequence:replied'`
        — the ONLY reason Python ever pauses a LinkedIn lead in place. A
        reply pauses the ONE enrollment the caller named, never every
        enrollment this person holds — that is `unsubscribe_lead`'s job."""
        person_id = self._person_id_for_email(email)
        if person_id is None:
            return False
        self.client.cancel_order(
            code="sequence:replied", by="dispatch",
            enrollment_id=f"{cid}#{person_id}",
        )
        return True

    def unsubscribe_lead(self, email: str) -> bool:
        """Resolves email->personId, reads `client.holding([personId])`
        and cancels EVERY non-terminal enrollment it names with code
        `'sequence:unsubscribed'`. `True` when every cancel answered
        (including the trivial case of zero non-terminal enrollments);
        `False` the moment any one cancel raises."""
        person_id = self._person_id_for_email(email)
        if person_id is None:
            return False
        holding = self.client.holding([person_id])
        cids = holding.get(person_id) or ()
        ok = True
        for cid in cids:
            try:
                self.client.cancel_order(
                    code="sequence:unsubscribed", by="dispatch",
                    enrollment_id=f"{cid}#{person_id}",
                )
            except Exception:
                ok = False
        return ok

    def cancel_lead(self, cid: str, email: str, code: str) -> bool:
        """An EXTRA method for any other code in `engine_client.CANCEL_CODES`
        — same email-first resolution as `pause_lead`/`unsubscribe_lead`,
        parameterised on the reason code so a caller never has to build
        the `enrollment_id` string itself."""
        person_id = self._person_id_for_email(email)
        if person_id is None:
            return False
        self.client.cancel_order(
            code=code, by="dispatch", enrollment_id=f"{cid}#{person_id}",
        )
        return True

    # --------------------------------------------------------------- analytics

    def analytics(self) -> list[dict]:
        """One row per campaign, `client.report_daily()`'s own shape
        passed through with our own field names layered on top.
        `enrollments_created` and `invitations_sent` are carried through as
        two SEPARATE numbers — `dispatch --max-push` bounds the first, the
        governor bounds the second, and folding them into one count would
        make neither boundary checkable from a run report.

        `report_daily()` returns a dict, never a bare list — its exact row
        key is genuinely undecided as of this unit's writing
        (`internal.report.daily` is WPU10's to fill in), so this reads
        defensively for the first key that actually holds a list among
        `('rows', 'campaigns', 'report')` rather than assuming one; an
        empty/unrecognised shape reads as zero rows, never a crash."""
        result = self.client.report_daily() or {}
        rows = []
        for key in ("rows", "campaigns", "report"):
            value = result.get(key)
            if isinstance(value, list):
                rows = value
                break
        out: list[dict] = []
        for row in rows:
            out.append({
                "campaign_id": row.get("campaignId"),
                "name": row.get("name"),
                "status": row.get("status"),
                "enrollments_created": row.get("enrollmentsCreated"),
                "invitations_sent": row.get("invitationsSent"),
            })
        return out

    def lead_cap(self, incoming: int) -> dict | None:
        """Our own engine has no workspace lead cap — always `None`."""
        return None

    # ---------------------------------------------------------------- webhooks

    def verify_webhook(self, headers: dict, raw_body: bytes) -> bool:
        """ALWAYS `False`. The engine owns ingress at
        `https://<deployment>.convex.site/unipile`; no Unipile payload is
        ever authenticated by the Python Lambda, and returning `True`
        would open a verification path that must not exist — there is
        nothing here for this method to actually check."""
        return False

    def normalise_event(self, payload: dict, headers: dict | None = None) -> Event | None:
        return to_event(payload, headers)

    # ------------------------------------------------------------- suppression

    def push_suppression(self, verdicts: list[dict], *, as_of: int) -> dict:
        """An EXTRA method unit 4 calls on every dispatch and every event-
        ingress write (G14) — delegates straight to
        `client.push_suppression`, which itself validates each verdict's
        shape (`personId`, `state` in `('clear', 'suppressed')`,
        `observedAt` int, `reasons` a subset of
        `engine_client.SUPPRESSION_REASONS`) before issuing any request.
        Verdicts and their `asOf` are the caller's job to build; this
        method adds nothing and drops nothing."""
        return self.client.push_suppression(verdicts, as_of=as_of)
