"""
`HeyReachProvider` — the whole `SendingProvider` surface
(`tools/ingest/provider.py`) against HeyReach, built for WPL1 of the
LinkedIn go-live (`context/process/11-linkedin-heyreach.md`). Modelled
line-for-line on `tools/ingest/smartlead.py`'s posture: the same dry-run
gate, the same read-back-or-it-didn't-happen discipline, the same
try/finally throwaway smoke.

Five hard rules, non-negotiable, all from the design:

1. **Auth is the HEADER `X-API-KEY`, never a query param.** Unlike
   Smartlead (`?api_key=`), HeyReach's own Postman collection puts the key
   in a header — so, unlike `smartlead.py`, there is no URL to redact for
   AUTH purposes. Headers are never logged and never put in an exception
   message (`_request` builds its error text from the method/path/status
   only).
2. **The identity key is `profileUrl`, never email.** A profile URL is
   NEVER canonicalised — `www.` and the exact trailing slash Attio holds
   (`01-crm-schema.md`) are kept byte-for-byte on every lead push,
   `campaigns_holding` lookup, and `pause_lead` resolution. Lowercasing or
   stripping it would silently create a second identity for the same
   person.
3. **The delay inversion lives ONLY here, and it runs through unit
   conversion too.** Ours is `Step.delay_after_days` — days to wait AFTER
   a step, last step always 0. HeyReach's `actionDelay` on a node is the
   wait BEFORE that node runs, so a node's delay is the PREVIOUS step's
   `delay_after_days` — `to_heyreach_delays`/`from_heyreach_delays` do this
   conversion, and `preflight.delays_ok` is never edited to learn it. This
   is the exact `[0, 3, 5]` vs `[3, 5, 0]` bug class that double-sent two
   live campaigns in September; getting the direction wrong here is the
   single easiest way to repeat it.
4. **HeyReach signs no webhook.** `verify_webhook` is token-only and always
   `True` — the `?k=<WEBHOOK_SECRET>` URL query param at the Vercel proxy
   (`tools/web-uploader/api/webhook.ts`) is the only gate that exists.
   Every webhook URL this module ever prints or persists (it carries that
   same `?k=` token) goes through `redact()` first.
5. **There is no `--apply` flag in this module.** The only write path that
   exists at all is `--smoke --smoke-write`'s own `zz-smoke-<date>` DRAFT,
   created and deleted inside one run in a try/finally.

## The sequence tree — a documented, smoke-refutable decision

HeyReach's sequence is a branching tree
(`conditionalNode`/`unconditionalNode`), not a flat list. The live tree in
`context/research/heyreach-api-2026-09-16.md` §6 reads: `CHECK_IS_CONNECTION`
conditional = "is connected"; `CONNECTION_REQUEST` conditional = "accepted";
`MESSAGE` conditional = END (replied → stop), unconditional = continue. This
module writes and reads the tree on exactly that reading:

- root `CONNECTION_REQUEST` (`actionDelay` = `seq.accept_wait_days`,
  `ACCEPT_CHECK_DAYS` = 7 by default — NEVER 0; see that constant's own
  comment for the accept-check bug a 0/1-day wait here causes) —
  `conditionalNode` (accepted) is the first `MESSAGE`, or a terminal `END`
  when there are no messages; `unconditionalNode` (not accepted) is a
  terminal `END`, or `VIEW_PROFILE → END` when `view_profile_on_no_accept`.
- each `MESSAGE` — `conditionalNode` is a terminal `END` (a reply stops the
  sequence); `unconditionalNode` is the next `MESSAGE`, or a terminal `END`
  after the last one.

`read_sequence_tree` is deliberately TOLERANT of a HeyReach-side
normalisation: it descends through a leading `CHECK_IS_CONNECTION` to find
the `CONNECTION_REQUEST`, then walks `unconditionalNode` from the first
message, skipping `VIEW_PROFILE`/`CHECK_IS_CONNECTION` nodes it meets along
the way, stopping at `END` or a null child. This reading is UNVERIFIED
against a live write — `--smoke`'s q4/q5 is the thing that actually proves
it, and a mismatch there is a hard smoke failure, not a soft one.

**The accept-check delay bug, fixed 2026-09-17** (finding sourced from
HeyReach's own help centre,
`context/research/linkedin-outreach-alternatives-2026-09-17.md`, "Two
design bugs to fix regardless of vendor"): the root `CONNECTION_REQUEST`
node's `actionDelay` is not only "wait before sending the request" — it
is also the wait HeyReach's own engine gives the conditional branch
before it checks whether the request was accepted. This module always
wrote `0` here (the first element `to_heyreach_delays` always produces),
so HeyReach checked immediately and routed everyone who accepted even a
moment later down the unconditional (not-accepted) branch, silently
ending their sequence. `ACCEPT_CHECK_DAYS = 7` is now the default
(HeyReach advises 7-12 days), `LinkedInSequence.accept_wait_days` is the
per-spec override (bounded 1..30 by `_check_accept_wait`), and
`_flatten_for_compare` reports it as its own tuple element — never folded
into `request_delay_after_days` (the SEPARATE accept -> message-1 wait)
or into any message's own delay — so `set_sequence`'s read-back check,
and `_flatten_for_compare`'s own callers, can never mistake one for the
other.

## LinkedIn has no BCC, no unsubscribe header, no per-seat numeric limit

`Campaign.bcc` and `.unsubscribe_header` are always `()`/`False` off this
provider — LinkedIn has neither concept, and WPL2's pre-flight must not
apply the email BCC gate to a LinkedIn row. `Account.daily_limit` is always
`0` — no per-seat numeric limit field exists on `li_account/GetAll`'s own
schema (research §3); the 40/seat/day rate is the planner's business
(WPL2), never invented here.

## The ledger vocabulary lives in `reasons.py` (U3), not here

This module's `_run_smoke` deferred-imports `HEYREACH_SMOKE_REASONS` and
`HEYREACH_SMOKE_FLAGS` from `.reasons`, exactly as `smartlead._run_smoke`
does for its own sibling constants — importing them at module level would
break `from tools.ingest import heyreach` if `reasons.py` ever lagged this
module in a future wave. `reasons.py` is the single source of truth for the
exact vocabulary (`HEYREACH_SMOKE_REASONS`/`HEYREACH_SMOKE_FLAGS`); in
particular `heyreach:activate_probe_started` is a `writes`-stage flag there
(raised against the `zz-smoke-<date>` row), never a `questions`-stage one —
`_run_smoke`'s q6 branch flags it on `writes`, not on `q6` itself, for
exactly that reason.

## Open issue: CONNECTION_NOTE_MAX, 280 vs 300

`decisions.md`'s 2026-09-16 18:16 entry says a note is "≤300 characters";
`11-linkedin-heyreach.md`'s copy description says "≤280". Per this unit's
instructions the stricter number is taken (`CONNECTION_NOTE_MAX = 280`).
This is a real ambiguity in the source documents, not a typo caught here —
flagged for Luka rather than guessed silently past.

Imports only from the standard library plus `.provider`, `.ledger`,
`.report` — never `attio.py`, `account_state.py`, `dispatch.py`,
`preflight.py`, or `events.py` at module level (a cycle, and this module
has to stay importable inside the Lambda). The `.reasons` import is
deferred into `_run_smoke` itself, for the reason given above.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date

from .provider import Account, Campaign, Event, Schedule, Step, Variant
from .ledger import Ledger
from .report import now_iso, write_report


# ══════════════════════════════════════════════════════════════════ constants

HEYREACH_BASE = "https://api.heyreach.io/api/public"
# Cloudflare-adjacent infrastructure in front of vendor APIs has banned the
# bare `Python-urllib/3.x` UA before (the Instantly precedent, tools/ingest/
# CLAUDE.md); send a real product string on every call regardless.
USER_AGENT = "gtm-hub-dispatch/1.0"

# Campaign-name cap. REFUSE longer, never truncate — campaign_reconcile
# matches by exact name, so a silently shortened name would never be found
# again.
HEYREACH_NAME_MAX = 50

# Connection-note cap. decisions.md's 2026-09-16 18:16 entry says <=300;
# 11-linkedin-heyreach.md's copy description says <=280. Per this unit's
# instructions, the STRICTER number wins until Luka resolves the
# discrepancy — see the module docstring's open issue.
CONNECTION_NOTE_MAX = 280

# The accept-check delay bug (HeyReach's help centre, via
# `context/research/linkedin-outreach-alternatives-2026-09-17.md`, "Two
# design bugs to fix regardless of vendor"): the CONNECTION_REQUEST node's
# own `actionDelay` doubles as the wait before its conditional branch
# checks "was this accepted?" — it is not merely "wait before sending the
# request" the way every other node's `actionDelay` reads. Before this
# fix `build_sequence_tree` always wrote `0` here (the first element
# `to_heyreach_delays` always produces), so HeyReach checked acceptance
# immediately and pushed EVERYONE who accepted even a moment later down
# the unconditional (not-accepted) branch, ending their sequence despite
# having said yes. HeyReach advises 7-12 days; `ACCEPT_CHECK_DAYS = 7` is
# the default, `LinkedInSequence.accept_wait_days` the per-spec override,
# bounded `ACCEPT_WAIT_MIN`..`ACCEPT_WAIT_MAX` by `_check_accept_wait`.
# This is a DIFFERENT number from `request_delay_after_days` (the wait
# between an ACCEPTED connection and message 1) — the two live on
# different wire nodes (the root CONNECTION_REQUEST's own `actionDelay`
# vs the first MESSAGE node's `actionDelay`) and must never be conflated,
# on the wire or in this module's own compare helpers
# (`_flatten_for_compare` reports them as two separate tuple elements).
ACCEPT_CHECK_DAYS = 7
ACCEPT_WAIT_MIN = 1
ACCEPT_WAIT_MAX = 30

# AddLeadsToCampaignV2's documented per-call cap.
LEAD_BATCH_MAX = 100

# Rate limit is genuinely unresolved (research §1c): HeyReach's own Postman
# "Get Started" page says 60/min; HeyReach's own blog and third-party docs
# (Swarmhit, Nango) say 300/min, shared org-wide across every integration.
# 60/min is the conservative number the research doc tells us to design
# for, and is comfortably under the higher 300/min figure either way. An
# env override lets --smoke's q1 (measured, not assumed) change this
# without a code edit.
HEYREACH_RATE_LIMIT_PER_MIN = 60

# No workspace-wide suppression endpoint exists (HeyReach's model is
# per-campaign StopLeadInCampaign) — see unsubscribe_lead's docstring.
HEYREACH_UNSUBSCRIBE_SUPPORTED = False

# No documented workspace or plan-tier lead cap exists anywhere checked —
# see lead_cap's docstring. `None` here, not 0: a caller must be able to
# tell "no ceiling" apart from "a ceiling of zero".
HEYREACH_LEAD_CAP = None

# The ONLY place a HeyReach status spelling lives in this repo — mirrors
# smartlead.SMARTLEAD_STATUS's role. Every one of the 8 documented statuses
# (research §3d) is covered; anything else -> "unknown", never a guess. The
# vendor's own word survives on Campaign.raw for anyone who needs to tell
# STARTING apart from IN_PROGRESS later.
HEYREACH_STATUS = {
    "DRAFT": "draft",
    "SCHEDULED": "draft",
    "STARTING": "active",
    "IN_PROGRESS": "active",
    "PAUSED": "paused",
    "FINISHED": "completed",
    "CANCELED": "stopped",
    "FAILED": "unhealthy",
}

# Copied VERBATIM from events.HEYREACH_EVENTS / events.HEYREACH_IGNORED
# (events.py:804-812) as plain module-level tuples — importing events.py
# here would pull in attio.py at module load time, exactly what this
# module must never do. A test in the sibling unit pins the two copies
# together so a future drift between this file and events.py is caught,
# not silently duplicated.
HEYREACH_IGNORED = ("message_reply_received",)

HEYREACH_EVENTS = (
    "connection_request_sent", "connection_request_accepted", "message_sent",
    "every_message_reply_received", "inmail_sent", "inmail_reply_received",
    "campaign_completed", "lead_auto_tagged_positive",
    "lead_auto_tagged_negative", "lead_tag_updated",
)

# The only HeyReach events with a provider.SEND_EVENTS equivalent. The other
# six names in HEYREACH_EVENTS (connection_request_sent/accepted,
# message_sent, inmail_sent, inmail_reply_received, lead_tag_updated) carry
# no send-event mapping here — see normalise_event's docstring for why that
# is correct rather than a gap.
SEND_EVENT_MAP = {
    "campaign_completed": "campaign_completed",
    "every_message_reply_received": "reply_received",
    "lead_auto_tagged_positive": "lead_interested",
    "lead_auto_tagged_negative": "lead_not_interested",
}

# Copied VERBATIM from events.HEYREACH_EVENT_ALIASES (events.py:839-842),
# same reason as the two tuples above. decisions.md 2026-09-16 18:26(d):
# the August-guessed `lead_auto_tagged_positive`/`_negative` spellings were
# REJECTED (400) when actually registering HeyReach's webhook — the real
# delivered enum names are `LEAD_AUTO_TAGGED_INTERESTED` /
# `_NOT_INTERESTED` (ids 79925/79923). `to_event` lowercases the incoming
# name before this lookup, so the keys here are already lowercase.
HEYREACH_EVENT_ALIASES = {
    "lead_auto_tagged_interested": "lead_auto_tagged_positive",
    "lead_auto_tagged_not_interested": "lead_auto_tagged_negative",
}

# `route_patch`'s two HeyReach endpoints. Field names beyond the exclusion
# flags are blog-documented only (research §3), never live-verified as a
# full list — an unrecognised field raises rather than guessing an
# endpoint for it.
_SETTINGS_FIELDS = frozenset({
    "name", "listId",
    "excludeContactedFromOtherCampaigns",
    "excludeHasOtherAccConversations",
    "excludeContactedFromSenderInOtherCampaign",
})
_SCHEDULE_FIELDS = frozenset({"timezone", "days", "start", "end", "schedule"})

# The three body shapes `set_sequence` tries in order on a 4xx, exactly like
# smartlead.ANALYTICS_PATHS does for its own unresolved path. The write
# shape for POST /campaign/UpdateSequence is UNVERIFIED (research §9) —
# this ladder is design risk #1 for this package.
_SEQUENCE_SHAPES: tuple[str, ...] = ("sequence", "campaignSequence", "sequence.rootNode")

# The two body shapes `campaigns_holding` tries in order on a 4xx.
_HOLDING_SHAPES: tuple[str, ...] = ("profileUrl", "linkedInProfileUrl")

# `lead_payload`'s four required-order customUserFields, when present —
# every remaining custom_variables/custom_fields key follows, sorted
# alphabetically. See lead_payload's docstring.
_ORDERED_CUSTOM_FIELDS: tuple[str, ...] = (
    "first_name", "company_name", "outreach_hook", "sender_first_name",
)


# ══════════════════════════════════════════════════════════════════ exceptions

class HeyReachError(RuntimeError):
    """Raised on any non-429 HTTP error, and on a write whose read-back
    proves it did not actually take. Never carries a header dict — only
    the method, path, and status."""


class HeyReachSequenceMismatch(HeyReachError):
    """`set_sequence`'s read-back compare did not match what was sent —
    design risk #1 for this package (the tree write shape is UNVERIFIED).
    `.sent` and `.read_back` are both the flattened `(note,
    accept_wait_days, request_delay_after_days, (body, delay)...)` tuples
    `_flatten_for_compare` produces, never the raw trees, so a caller can
    print a meaningful diff without re-deriving the flattening itself."""

    def __init__(self, sent, read_back) -> None:
        self.sent = sent
        self.read_back = read_back
        super().__init__(f"heyreach sequence mismatch: sent {sent!r}, read back {read_back!r}")


class HeyReachCreateIncomplete(HeyReachError):
    """`create_campaign()`'s multi-call sequence left something unverified.
    `campaign_id` is always set (the campaign DOES exist, just not
    correctly) and `problems` lists every field that failed its read-back —
    verbatim shape of `smartlead.SmartleadCreateIncomplete`, so a later
    package can report `check:incomplete_build` against either provider the
    same way."""

    def __init__(self, campaign_id: str, problems: list[str]) -> None:
        self.campaign_id = campaign_id
        self.problems = list(problems)
        super().__init__(
            f"heyreach campaign {campaign_id} incomplete: {'; '.join(problems)}"
        )


# ══════════════════════════════════════════════════════════ the sequence model

@dataclass(frozen=True)
class LinkedInSequence:
    """The shared contract this package and WPL3 build against.

    `note` — "" is the no-note connection-request variant; longer than
    `CONNECTION_NOTE_MAX` is refused, never truncated (copy is never
    silently edited).

    `messages` — each `Step`'s `variants[0].body` is the message text;
    `delay_after_days` is the days to wait AFTER it, our own after-
    semantics; the last message's `delay_after_days` MUST be 0. A message
    `Step` carrying more than one enabled `Variant` is refused: HeyReach's
    `payload.messages` list's multi-entry meaning (A/B vs a spintax pool)
    is UNVERIFIED, and today's A/B is already done as two separate
    campaigns (note vs no-note) — refusing here costs nothing real.

    `request_delay_after_days` — days between an accept and message 1.

    `accept_wait_days` — days the CONNECTION_REQUEST node waits before its
    own conditional branch checks "was this accepted?" — a DIFFERENT
    number from `request_delay_after_days` above, which only governs the
    accept -> message-1 gap once acceptance is already detected. Defaults
    to `ACCEPT_CHECK_DAYS` (7); `build_sequence_tree` refuses anything
    outside `ACCEPT_WAIT_MIN`..`ACCEPT_WAIT_MAX` (1..30) via
    `_check_accept_wait` — see the module constant's own comment for the
    bug this exists to prevent. Like `view_profile_on_no_accept` below,
    this field has no representation in the flat `Step` tuple and is
    therefore lost (reset to the `ACCEPT_CHECK_DAYS` default) on a
    `steps_from_sequence` → `sequence_from_steps` round trip — a known,
    documented lossy edge, not a bug.

    `view_profile_on_no_accept` — whether the "not accepted" branch views
    the profile before ending, instead of ending immediately. This field
    has no representation in the flat `Step` tuple and is therefore lost
    on a `steps_from_sequence` → `sequence_from_steps` round trip — a
    known, documented lossy edge, not a bug.
    """

    note: str = ""
    messages: tuple[Step, ...] = ()
    request_delay_after_days: int = 0
    accept_wait_days: int = ACCEPT_CHECK_DAYS
    view_profile_on_no_accept: bool = False


def _check_note(note: str) -> None:
    if len(note) > CONNECTION_NOTE_MAX:
        raise HeyReachError(
            f"connection note is {len(note)} characters, over the "
            f"{CONNECTION_NOTE_MAX}-character cap — copy is never truncated, "
            f"only refused"
        )


def _check_accept_wait(days: int) -> None:
    """`ACCEPT_WAIT_MIN`..`ACCEPT_WAIT_MAX` (1..30), refused outside that
    range — never clamped. A delay of 1 is exactly the bug this field
    exists to prevent (HeyReach advises 7-12); a delay past 30 is refused
    on the same "don't guess, refuse" posture as `_check_note`, not
    because 30 is independently documented anywhere."""
    if not (ACCEPT_WAIT_MIN <= days <= ACCEPT_WAIT_MAX):
        raise HeyReachError(
            f"accept_wait_days must be between {ACCEPT_WAIT_MIN} and "
            f"{ACCEPT_WAIT_MAX} (HeyReach advises 7-12 days; got {days}) — "
            f"a delay of 1 pushes anyone who accepts even a moment later "
            f"down the not-accepted branch and ends their sequence"
        )


def _check_single_variant(step: Step, *, where: str) -> None:
    enabled = [v for v in step.variants if not v.disabled]
    if len(enabled) > 1:
        raise HeyReachError(
            f"{where}: a HeyReach message step may carry only one enabled "
            f"variant — payload.messages' multi-entry meaning (A/B vs a "
            f"spintax pool) is UNVERIFIED, and today's A/B split is already "
            f"two separate campaigns (note vs no-note), so refusing costs "
            f"nothing real"
        )


def sequence_from_steps(steps) -> LinkedInSequence:
    """The Step -> LinkedInSequence half of the bridge.

    `steps[0]` is ALWAYS the connection request: `variants[0].body` is the
    note text (empty string = no-note) and its `delay_after_days` becomes
    `request_delay_after_days`. `steps[1:]` are the messages, in order,
    unchanged. `accept_wait_days` has no `Step` representation and always
    comes back at its `ACCEPT_CHECK_DAYS` default here — the same
    documented, lossy edge `view_profile_on_no_accept` already has on this
    bridge, not a bug. An empty `steps` returns an all-default
    `LinkedInSequence` (no note, no messages) rather than raising —
    `set_sequence` may legitimately be asked to clear a sequence to
    nothing."""
    steps = list(steps)
    if not steps:
        return LinkedInSequence()
    request = steps[0]
    note = request.variants[0].body if request.variants else ""
    _check_note(note)
    messages: list[Step] = []
    for step in steps[1:]:
        _check_single_variant(step, where="sequence_from_steps")
        messages.append(step)
    return LinkedInSequence(
        note=note, messages=tuple(messages),
        request_delay_after_days=request.delay_after_days,
    )


def steps_from_sequence(seq: LinkedInSequence | None) -> tuple[Step, ...]:
    """The exact inverse of `sequence_from_steps`, except for
    `view_profile_on_no_accept` and `accept_wait_days` — see
    `LinkedInSequence`'s docstring for why those two fields are a
    documented, deliberate loss on this bridge (neither has a `Step`
    slot to survive in). `None` returns `()`, matching
    `assemble_campaign`'s convention for a campaign with no readable
    sequence."""
    if seq is None:
        return ()
    request = Step(delay_after_days=seq.request_delay_after_days,
                   variants=(Variant(body=seq.note),))
    return (request,) + tuple(seq.messages)


# ══════════════════════════════════════════════════════════ pure functions

_REDACT_RE = re.compile(r"([?&](?:k|api_key)=)[^&]*")

# The `{{token}}` <-> HeyReach single-brace `{token}` rewrite (WPL3 contract,
# CLAUDE.md: "the {{token}} <-> HeyReach single-brace {token} rewrite live
# INSIDE heyreach.py on both write and read"). copy_doc.py's LinkedIn parser
# carries the repo's own `{{first_name}}` spelling through byte-for-byte —
# no rename, no transformation — so if this module doesn't do the rewrite,
# nobody does, and every message ships with literal double braces (the copy
# doc's own `{{first_name}}, {{outreach_hook}}` text, unrewritten, renders
# as `{name}` on HeyReach's engine at best and dead text at worst). The two
# regexes are each other's exact inverse: `_DOUBLE_TOKEN_RE` only matches a
# genuinely doubled brace pair (so a lone `{x}` already in HeyReach's own
# spelling is left alone on write), and `_SINGLE_TOKEN_RE`'s negative
# lookbehind/lookahead only matches a brace that is NOT part of a doubled
# pair (so a `{{x}}` that somehow survived a write untouched is never
# double-wrapped into `{{{{x}}}}` on read).
_DOUBLE_TOKEN_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")
_SINGLE_TOKEN_RE = re.compile(r"(?<!\{)\{\s*([A-Za-z0-9_]+)\s*\}(?!\})")


def to_heyreach_tokens(text: str) -> str:
    """PURE: our `{{token}}` spelling -> HeyReach's own single-brace
    `{token}` templating syntax. Called on every message/note body right
    before it goes into `payload.messages`/`fallbackMessage` — never
    earlier, so `LinkedInSequence`/`Step`/`Variant` (and everything
    upstream of them, `copy_doc.py` included) keep carrying the repo's
    own `{{...}}` spelling untouched. A token this module doesn't
    recognise (anything not `[A-Za-z0-9_]+` inside doubled braces) is left
    exactly as written — never guessed at, never dropped."""
    return _DOUBLE_TOKEN_RE.sub(lambda m: "{" + m.group(1) + "}", text)


def from_heyreach_tokens(text: str) -> str:
    """PURE: the exact inverse of `to_heyreach_tokens`, applied to a
    message/note body the instant it's pulled out of a HeyReach node's
    `payload`, before it becomes a `Step`/`Variant` body. A live tree
    predating this rewrite (or written outside this codebase, e.g. the
    hand-built Solar campaign) still round-trips: whatever single-brace
    token it carries comes back double-braced, symmetrically, with its
    original casing preserved."""
    return _SINGLE_TOKEN_RE.sub(lambda m: "{{" + m.group(1) + "}}", text)


# Confirmed finding: `build_sequence_tree` used to write the SAME templated
# text onto both `payload.messages` and `payload.fallbackMessage`, so an
# unresolved variable (e.g. `sender_first_name` when `_fill_sender_first_name`
# deliberately leaves it unset — see that function's own docstring) shipped
# as the literal `{token}` string with no fallback able to save it. HeyReach's
# own live tree (`fixtures/heyreach/campaign_sequence_502268.json`, quoted in
# `context/research/heyreach-api-2026-09-16.md` §6) shows `fallbackMessage`
# is meant to be the variable-FREE alternative: `messages: ["Hey {FIRST_NAME},
# quick question - ..."]` vs `fallbackMessage: "Hey, quick question - ..."`.
# `_FALLBACK_TOKEN_RE` strips every already-rewritten single-brace `{token}`
# PLUS one immediately preceding space (when there is one) — "Hey {FIRST_NAME},
# quick" -> "Hey, quick", matching that live example exactly — leaving a
# clean, non-empty string HeyReach can always send even when the primary
# template's variable can't be resolved for a given lead.
_FALLBACK_TOKEN_RE = re.compile(r"\s*\{[A-Za-z0-9_]+\}")


def _fallback_text(heyreach_text: str) -> str:
    """PURE: takes text already in HeyReach's single-brace spelling (i.e.
    already run through `to_heyreach_tokens`) and strips every `{token}` —
    the variable-free alternative HeyReach's own `fallbackMessage` field is
    meant to hold. Never round-tripped: `read_sequence_tree` always reads
    `payload.messages[0]` first and only falls back to `fallbackMessage`
    itself when `messages` is empty, so this is a write-only derivation
    with no read-side counterpart to keep in sync."""
    return re.sub(r" {2,}", " ", _FALLBACK_TOKEN_RE.sub("", heyreach_text)).strip()


def redact(url: str) -> str:
    """Replace the value of a `k=` OR `api_key=` query parameter with a
    literal '***' by direct regex substitution — never a parse/rebuild
    through `urlencode`, which would re-encode '***' into something
    grep-unfriendly. Every one of HeyReach's 9 registered webhook URLs
    carries `?k=<WEBHOOK_SECRET>`; every webhook URL this module prints or
    persists into a run report goes through this first. Safe on a URL with
    no such parameter at all (returned unchanged)."""
    return _REDACT_RE.sub(r"\1***", url)


def status_word(raw) -> str:
    """Case- and whitespace-insensitive `HEYREACH_STATUS` lookup. `None`, a
    non-string, or a spelling HeyReach hasn't documented all read the same
    way: "unknown" — never a guessed status."""
    if not isinstance(raw, str):
        return "unknown"
    return HEYREACH_STATUS.get(raw.strip().upper(), "unknown")


def to_heyreach_delays(after: list[int]) -> list[int]:
    """Ours (`after[i]` = days to wait AFTER step i, last step 0) into
    HeyReach's node (BEFORE) delays: `before[0] = 0`, `before[i] =
    after[i-1]`. `[] -> []`; `[0, 3, 7, 0] -> [0, 0, 3, 7]`.

    Identical arithmetic to `smartlead.to_smartlead_delays` — the
    inversion is the same shape on both providers, just a different vendor
    field name (`actionDelay` here, `seq_delay_details.delay_in_days`
    there)."""
    if not after:
        return []
    return [0] + list(after[:-1])


def from_heyreach_delays(before: list[int]) -> list[int]:
    """The exact inverse of `to_heyreach_delays`. `[] -> []`;
    `[0, 0, 3, 7] -> [0, 3, 7, 0]`."""
    if not before:
        return []
    return list(before[1:]) + [0]


def _node_delay_days(node: dict) -> int:
    """A node's own `actionDelay` converted to days. `HOUR`-unit delays
    flatten by integer division (`hours // 24`) — sub-day HOUR delays
    therefore flatten to 0 and are NOT round-trippable; that is a known
    lossy edge (documented on `read_sequence_tree`), not a bug."""
    delay = node.get("actionDelay") or 0
    unit = str(node.get("actionDelayUnit") or "DAY").upper()
    try:
        delay = int(delay)
    except (TypeError, ValueError):
        return 0
    return delay // 24 if unit == "HOUR" else delay


def build_sequence_tree(seq: LinkedInSequence) -> dict:
    """Our spec -> HeyReach's node tree. See the module docstring's
    "sequence tree" section for the branching decision this encodes.

    Every node carries `nodeType`, `actionDelay`, `actionDelayUnit: "DAY"`.
    The root is a `CONNECTION_REQUEST` whose `actionDelay` is
    `seq.accept_wait_days` (`ACCEPT_CHECK_DAYS` = 7 by default) — NOT the
    `0` the first element of `to_heyreach_delays` would otherwise produce.
    This is the accept-check wait, not a "wait before sending" delay: per
    the module constant's own comment, HeyReach's root node uses this
    same `actionDelay` to decide when its conditional branch checks
    whether the request was accepted, and a too-short wait here pushes a
    later-accepting lead down the unconditional branch and ends their
    sequence regardless of the real acceptance. Its `conditionalNode`
    (accepted) is the first `MESSAGE`, or a terminal `END` with no
    messages at all; its `unconditionalNode` (not accepted) is a terminal
    `END`, or `VIEW_PROFILE -> END` when `view_profile_on_no_accept`. Each
    `MESSAGE`'s `actionDelay` is its BEFORE delay (the previous step's
    `delay_after_days`, via `to_heyreach_delays` — message 1's own
    `actionDelay` is `seq.request_delay_after_days`, the accept -> message-1
    gap, a different number from the root's own `accept_wait_days`); its
    `conditionalNode` is always a terminal `END` (a reply stops the
    sequence); its `unconditionalNode` is the next `MESSAGE`, or a
    terminal `END` after the last one.

    Every note/message body is run through `to_heyreach_tokens` right
    before it lands in `payload.messages`; `payload.fallbackMessage` is
    then derived from that same text via `_fallback_text` — the
    variable-FREE alternative, never the identical templated string (a
    confirmed finding: shipping the same text on both fields left an
    unresolved variable with no fallback able to save it). The note
    length check below still runs against the ORIGINAL `{{token}}`
    spelling `seq.note` carries, never the rewritten text, since
    `CONNECTION_NOTE_MAX` is a cap on the copy as written, not on the
    HeyReach-side template string.

    Raises `HeyReachError` on a note over `CONNECTION_NOTE_MAX`, on an
    `accept_wait_days` outside `ACCEPT_WAIT_MIN`..`ACCEPT_WAIT_MAX`, on any
    message step carrying more than one enabled variant, or when the last
    message's `delay_after_days` is not 0 (the sequence-model invariant)."""
    _check_note(seq.note)
    _check_accept_wait(seq.accept_wait_days)
    for step in seq.messages:
        _check_single_variant(step, where="build_sequence_tree")
    if seq.messages and seq.messages[-1].delay_after_days != 0:
        raise HeyReachError(
            "build_sequence_tree: the last message step must have "
            "delay_after_days == 0"
        )

    after_list = [seq.request_delay_after_days] + [m.delay_after_days for m in seq.messages]
    before_list = to_heyreach_delays(after_list)

    def end_node() -> dict:
        return {"nodeType": "END", "actionDelay": 0, "actionDelayUnit": "DAY"}

    next_node: dict | None = None
    for i in range(len(seq.messages) - 1, -1, -1):
        step = seq.messages[i]
        text = step.variants[0].body if step.variants else ""
        text = to_heyreach_tokens(text)
        next_node = {
            "nodeType": "MESSAGE",
            "actionDelay": before_list[i + 1],
            "actionDelayUnit": "DAY",
            "payload": {"messages": [text], "fallbackMessage": _fallback_text(text)},
            "conditionalNode": end_node(),
            "unconditionalNode": next_node if next_node is not None else end_node(),
        }
    first_message = next_node

    if seq.view_profile_on_no_accept:
        no_accept: dict = {
            "nodeType": "VIEW_PROFILE", "actionDelay": 0, "actionDelayUnit": "DAY",
            "unconditionalNode": end_node(),
        }
    else:
        no_accept = end_node()

    note = to_heyreach_tokens(seq.note)
    return {
        "nodeType": "CONNECTION_REQUEST",
        # The accept-check wait, NEVER `before_list[0]` (which
        # `to_heyreach_delays` always produces as a bare `0`) — see this
        # function's own docstring and the `ACCEPT_CHECK_DAYS` module
        # constant for why `0` here is a live bug, not a harmless default.
        "actionDelay": seq.accept_wait_days,
        "actionDelayUnit": "DAY",
        "payload": {"messages": [note], "fallbackMessage": _fallback_text(note),
                    "toBeWithdrawnAfterDays": 21},
        "conditionalNode": first_message if first_message is not None else end_node(),
        "unconditionalNode": no_accept,
    }


def read_sequence_tree(tree: dict | None) -> LinkedInSequence | None:
    """Flatten a HeyReach tree back into a `LinkedInSequence` — TOLERANT,
    because HeyReach may wrap or normalise what was written: if the root
    is `CHECK_IS_CONNECTION`, descend its `unconditionalNode` to find the
    `CONNECTION_REQUEST`. From there, take `conditionalNode` to reach the
    first message, then follow `unconditionalNode` repeatedly, collecting
    `MESSAGE` nodes and SKIPPING `VIEW_PROFILE` / `CHECK_IS_CONNECTION`
    nodes, stopping at `END` or a null child.

    Delays are recovered via `from_heyreach_delays` on the collected
    BEFORE-delays (see `build_sequence_tree`'s docstring for the forward
    direction this inverts). `HOUR`-unit delays flatten to days by integer
    division and are therefore not round-trippable below 24 hours — a
    known lossy edge, not a bug.

    Every note/message body is run through `from_heyreach_tokens` before
    it lands on the returned `LinkedInSequence` — the exact inverse of
    `build_sequence_tree`'s own `to_heyreach_tokens` call, and the read
    half of the ONLY place the `{{token}}` <-> `{token}` rewrite happens
    (module docstring, "The sequence tree" section).

    `accept_wait_days` is read directly off the root `CONNECTION_REQUEST`
    node's OWN `actionDelay` — a separate read from the `before` list
    below, which starts at a synthetic `0` that has never represented the
    root's real wire value (see that list's own comment) and exists only
    to recover `request_delay_after_days`/the message delays via
    `from_heyreach_delays`. Conflating the two would silently make a
    HeyReach-side normalisation of the accept-check wait invisible to
    `_flatten_for_compare`'s own read-back check — the exact class of bug
    that motivated splitting them.

    Returns `None` when no `CONNECTION_REQUEST` is found anywhere in the
    tree (including a bare `None`/`{}` input)."""
    node = tree
    if isinstance(node, dict) and node.get("nodeType") == "CHECK_IS_CONNECTION":
        node = node.get("unconditionalNode")
    if not isinstance(node, dict) or node.get("nodeType") != "CONNECTION_REQUEST":
        return None

    accept_wait_days = _node_delay_days(node)

    payload = node.get("payload") or {}
    msgs = payload.get("messages") or []
    note = from_heyreach_tokens(msgs[0] if msgs else (payload.get("fallbackMessage") or ""))

    no_accept = node.get("unconditionalNode")
    view_profile_on_no_accept = (
        isinstance(no_accept, dict) and no_accept.get("nodeType") == "VIEW_PROFILE"
    )

    texts: list[str] = []
    # A synthetic placeholder, NOT the root node's own `actionDelay` (that
    # value is `accept_wait_days`, read separately above) — this `0` only
    # seeds `from_heyreach_delays`'s BEFORE-list convention so
    # `request_delay_after_days`/the message delays fall out at the right
    # offsets; it has never stood for a real wire value on this node.
    before: list[int] = [0]
    current = node.get("conditionalNode")
    while isinstance(current, dict):
        ntype = current.get("nodeType")
        if ntype == "MESSAGE":
            before.append(_node_delay_days(current))
            mpayload = current.get("payload") or {}
            mmsgs = mpayload.get("messages") or []
            texts.append(from_heyreach_tokens(mmsgs[0] if mmsgs else (mpayload.get("fallbackMessage") or "")))
            current = current.get("unconditionalNode")
        elif ntype in ("VIEW_PROFILE", "CHECK_IS_CONNECTION"):
            current = current.get("unconditionalNode")
        else:
            break

    after_list = from_heyreach_delays(before)
    request_delay_after_days = after_list[0] if after_list else 0
    message_delays = after_list[1:]
    messages = tuple(
        Step(delay_after_days=(message_delays[i] if i < len(message_delays) else 0),
             variants=(Variant(body=text),))
        for i, text in enumerate(texts)
    )
    return LinkedInSequence(note=note, messages=messages,
                            request_delay_after_days=request_delay_after_days,
                            accept_wait_days=accept_wait_days,
                            view_profile_on_no_accept=view_profile_on_no_accept)


def _flatten_for_compare(seq: LinkedInSequence) -> tuple:
    """PURE: the shape `set_sequence`'s read-back compare and
    `HeyReachSequenceMismatch.sent`/`.read_back` both use — note,
    `accept_wait_days`, `request_delay_after_days`, then each message's
    `(body, delay_after_days)` in order. Four elements, not three: a
    caller comparing `.sent`/`.read_back` (or reading this tuple directly)
    always finds the accept-check wait at index 1, on its own, never
    merged into the message-delay tuple at index 3 — the exact confusion
    this function's own contract exists to rule out (WPL5: "make sure the
    reader/flattener reports the accept wait separately from message
    delays").

    `accept_wait_days` (the root `CONNECTION_REQUEST` node's own
    `actionDelay` — see `ACCEPT_CHECK_DAYS`'s module comment) and
    `request_delay_after_days` (the accept -> message-1 wait) are BOTH
    compared EXPLICITLY and separately, neither folded into message 1's
    own tuple — a prior version of this docstring claimed
    `request_delay_after_days` was "folded in implicitly", which was
    false: `build_sequence_tree` writes it onto message 1's node
    `actionDelay` (a wire field distinct from
    `messages[0].delay_after_days`, the wait AFTER message 1), and
    `read_sequence_tree` recovers it onto
    `LinkedInSequence.request_delay_after_days`, a field this tuple used to
    never look at. Without either explicit element here, two sequences
    differing only in `accept_wait_days` or only in
    `request_delay_after_days` flatten identically and a HeyReach-side
    normalisation of either delay passes `set_sequence`'s read-back gate
    unnoticed — the one write shape (design risk #1) this comparison
    exists to police."""
    return (
        seq.note,
        seq.accept_wait_days,
        seq.request_delay_after_days,
        tuple((s.variants[0].body if s.variants else "", s.delay_after_days)
             for s in seq.messages),
    )


def lead_payload(lead: dict) -> dict:
    """PURE: one Attio-shaped lead -> HeyReach's `lead` object.

    `profileUrl` — from `linkedin` / `linkedin_url` / `profile_url` /
    `profileUrl`, in that order, REQUIRED (raises `HeyReachError` when
    absent or blank) and passed through BYTE-FOR-BYTE: never lowercased,
    never stripped of `www.` or a trailing slash. This is the identity key
    HeyReach actually uses — see the module docstring's rule 2.

    `firstName`/`lastName`/`companyName`/`position`/`emailAddress`/
    `location` are optional and omitted when empty.

    `customUserFields` is a list of `{"name": ..., "value": str(v)}` in a
    DETERMINISTIC order: first the four the design requires, in this exact
    order, when a value exists — `first_name`, `company_name`,
    `outreach_hook`, `sender_first_name` — then every remaining key of
    `lead["custom_variables"]` (falling back to `lead["custom_fields"]`)
    sorted alphabetically. Names are kept VERBATIM — HeyReach's copy
    templating is single curly braces (`{first_name}`), not Instantly/
    Smartlead's `{{...}}`, and whether a name may contain `_` is UNVERIFIED
    (confirming it needs a live lead push, which this package's guardrail
    forbids — an open smoke question, NOT ATTEMPTED, see `_run_smoke` q8).
    Never truncated — no cap is documented."""
    profile_url = (lead.get("linkedin") or lead.get("linkedin_url")
                  or lead.get("profile_url") or lead.get("profileUrl"))
    if not profile_url or not str(profile_url).strip():
        raise HeyReachError(
            "lead_payload: profileUrl is required (linkedin / linkedin_url / "
            "profile_url / profileUrl) and must not be blank — HeyReach's "
            "identity key is the profile URL, never email"
        )

    obj: dict = {"profileUrl": profile_url}
    for target, value in (
        ("firstName", lead.get("first_name")),
        ("lastName", lead.get("last_name")),
        ("companyName", lead.get("company_name") or lead.get("company")),
        ("position", lead.get("title") or lead.get("position")),
        ("emailAddress", lead.get("email")),
        ("location", lead.get("location")),
    ):
        if value not in (None, ""):
            obj[target] = value

    custom = dict(lead.get("custom_variables") or lead.get("custom_fields") or {})
    fields: list[dict] = []
    for key in _ORDERED_CUSTOM_FIELDS:
        value = custom.get(key)
        if value not in (None, ""):
            fields.append({"name": key, "value": str(value)})
    for key in sorted(k for k in custom if k not in _ORDERED_CUSTOM_FIELDS):
        value = custom[key]
        if value not in (None, ""):
            fields.append({"name": key, "value": str(value)})
    if fields:
        obj["customUserFields"] = fields
    return obj


def _fill_sender_first_name(payload: dict, seat_id: int, by_id: dict[int, "Account"]) -> None:
    """PURE (mutates only `payload`, never `by_id`): the WPL2 contract's
    other half. `dispatch.py` deliberately never sends `sender_first_name`
    — it's HeyReach's own sender variable, meant to be "filled from the
    seat pairing at push time" (dispatch.py's own comment,
    `LINKEDIN_CUSTOM_VARS`'s docstring) — and until this function existed
    nothing else filled it either, so every LinkedIn sign-off shipped
    unresolved. Called once per lead, AFTER the seat this lead will
    actually pair with is chosen (round robin or explicit `sender_id`),
    never before: the whole point is to sign with the seat that is
    actually sending, not a guess made before pairing.

    A lead that already carries its own `sender_first_name` (only possible
    together with an explicit `sender_id` — `add_leads`' HARD INVARIANT
    refuses the other combination) is left untouched; this never
    overwrites a caller's own explicit value. When the seat's name isn't
    resolvable — `li_account/GetAll`'s documented 0-seats gap (research
    §3) — the field is left unset rather than invented; a caller signing
    an unresolvable seat was already accepting that gap for every other
    seat-derived fact this module carries."""
    fields = payload.get("customUserFields") or []
    if any(f.get("name") == "sender_first_name" for f in fields):
        return
    acct = by_id.get(int(seat_id))
    first_name = None
    if acct is not None:
        first_name = acct.raw.get("firstName") or (
            acct.from_name.split()[0] if acct.from_name else None
        )
    if not first_name:
        return
    # Insert at the position `lead_payload`'s own DETERMINISTIC ordering
    # would have used — right after whichever of the three earlier
    # ordered fields (first_name, company_name, outreach_hook) are
    # present, and before every alphabetical extra — never appended
    # blindly to the end.
    insert_at = sum(1 for f in fields if f.get("name") in _ORDERED_CUSTOM_FIELDS)
    fields.insert(insert_at, {"name": "sender_first_name", "value": str(first_name)})
    payload["customUserFields"] = fields


def _campaign_ids_from_holding(obj) -> set[str]:
    """Defensive parse of `GetCampaignsForLead`'s response — a bare list of
    ids, a list of campaign objects, or `{"items": [...]}`. Never assumes a
    single-campaign response is complete, the same posture
    `smartlead._campaign_ids_from_lead` documents."""
    ids: set[str] = set()
    if obj is None:
        return ids
    if isinstance(obj, dict) and isinstance(obj.get("items"), list):
        obj = obj["items"]
    rows = obj if isinstance(obj, list) else [obj]
    for row in rows:
        if isinstance(row, dict):
            cid = row.get("id") or row.get("campaignId")
            if cid is not None:
                ids.add(str(cid))
        elif isinstance(row, (int, str)):
            ids.add(str(row))
    return ids


def assemble_campaign(camp: dict, tree: dict | None, seats: dict[str, Account] | None = None) -> Campaign:
    """PURE: the campaign dict, the (possibly `None`) sequence tree, and the
    (possibly `None`) fleet folded into one `Campaign`.

    `senders` — one entry per id in `campaignAccountIds`: the seat's
    lowercased `emailAddress` when `seats` can resolve it, else the literal
    `f"heyreach:{seat_id}"` — so a judge can still see a seat is assigned
    even while `li_account/GetAll` returns 0 live seats (research §3).

    `bcc=()` and `unsubscribe_header=False` ALWAYS — LinkedIn has neither
    concept; WPL2's pre-flight must not apply the email BCC gate to a
    LinkedIn row. `text_only=True` always (no HTML on LinkedIn). Both
    tracking flags are always `False` — HeyReach's tracking is per-account
    UI configuration, not a per-campaign field this object carries.

    `raw = {**camp, "sequence_tree": tree}` so `campaignAccountIds`,
    `linkedInUserListId` and `organizationUnitId` survive on the Campaign
    for a later package that needs them."""
    cid = str(camp.get("id") or "")
    name = camp.get("name")
    status = status_word(camp.get("status"))

    seq = read_sequence_tree(tree)
    steps = steps_from_sequence(seq) if seq is not None else ()

    by_id: dict[str, Account] = {}
    if seats:
        for acct in seats.values():
            raw_id = acct.raw.get("id")
            if raw_id is not None:
                by_id[str(raw_id)] = acct

    senders: list[str] = []
    for seat_id in camp.get("campaignAccountIds") or []:
        key = str(seat_id)
        acct = by_id.get(key)
        email = (acct.raw.get("emailAddress") or "").strip().lower() if acct else ""
        senders.append(email or f"heyreach:{key}")

    schedule = None
    sched_raw = camp.get("campaignSchedule") or camp.get("schedule")
    if isinstance(sched_raw, dict):
        days_raw = sched_raw.get("days") or sched_raw.get("days_of_the_week") or []
        schedule = Schedule(
            timezone=sched_raw.get("timezone") or sched_raw.get("tz"),
            days=tuple(sorted(int(d) for d in days_raw)),
            start=sched_raw.get("start") or sched_raw.get("startHour"),
            end=sched_raw.get("end") or sched_raw.get("endHour"),
            raw=sched_raw,
        )

    return Campaign(
        id=cid,
        name=name,
        status=status,
        steps=steps,
        senders=tuple(senders),
        bcc=(),
        text_only=True,
        unsubscribe_header=False,
        link_tracking=False,
        open_tracking=False,
        schedule=schedule,
        raw={**camp, "sequence_tree": tree},
    )


def analytics_row(campaign: Campaign, stats: dict) -> dict:
    """PURE: one row of `HeyReachProvider.analytics()`. `leads_count` is
    `None`, never `0` — `stats/GetOverallStats` does not carry a lead-list
    size at all, and `0` would silently read as a fact rather than a
    missing measurement."""
    overall = stats.get("overallStats") if isinstance(stats, dict) else None
    overall = overall if isinstance(overall, dict) else (stats if isinstance(stats, dict) else {})
    connections_sent = overall.get("connectionsSent") or 0
    return {
        "campaign_id": campaign.id,
        "name": campaign.name,
        "status": campaign.status,
        "connections_sent": connections_sent,
        "connections_accepted": overall.get("connectionsAccepted") or 0,
        "messages_sent": overall.get("messagesSent") or 0,
        "replies": overall.get("totalMessageReplies") or 0,
        "auto_tagged_interested": overall.get("autoTaggedInterested") or 0,
        "contacted_count": connections_sent,
        "leads_count": None,
    }


def route_patch(patch: dict) -> dict:
    """PURE: splits one patch dict across HeyReach's two settings/schedule
    endpoints — the one place the Protocol's single-patch shape is routed
    to two HeyReach calls. Always returns both keys (possibly empty). An
    unrecognised field raises `ValueError` naming it, never a guessed
    endpoint — same posture as `smartlead.route_patch`."""
    buckets: dict[str, dict] = {"settings": {}, "schedule": {}}
    for key, value in patch.items():
        if key in _SETTINGS_FIELDS:
            buckets["settings"][key] = value
        elif key in _SCHEDULE_FIELDS:
            buckets["schedule"][key] = value
        else:
            raise ValueError(f"route_patch: unrecognised field {key!r} — no HeyReach endpoint mapped for it")
    return buckets


def _write_verified(desired, actual) -> bool:
    """PURE: did a written field's read-back value actually match what was
    sent? Never truthiness — a list/tuple compares as an unordered set of
    string-cast values (field order is never semantically meaningful for
    anything this module writes); everything else compares by `==` first,
    falling back to a string-cast comparison. Identical logic to
    `smartlead._write_verified`, the exact trap it documents."""
    if isinstance(desired, (list, tuple)) or isinstance(actual, (list, tuple)):
        return {str(v) for v in (desired or [])} == {str(v) for v in (actual or [])}
    if desired == actual:
        return True
    return str(desired) == str(actual)


def _read_back_value(raw: dict, field: str):
    """PURE: translates a `route_patch`/write-side field NAME
    (`_SETTINGS_FIELDS`/`_SCHEDULE_FIELDS`'s own vocabulary) into the value
    actually sitting on a raw `GET /campaign/GetById` body, for
    `update_campaign`'s read-back compare — the exact class of bug
    `smartlead.py` spent three WP12 review passes on and fixed there
    (`tools/ingest/CLAUDE.md`: "compared the WRITE-side field name against
    the raw GET body"), reintroduced here because `raw` never carries a
    write-side name verbatim for two of these fields:

    - `listId` reads back as `linkedInUserListId` on `GetById`
      (`fixtures/heyreach/campaign_get_by_id_502268.json`), never `listId`
      — comparing `raw.get("listId")` against a real int always reads
      `None`, an unconditional false mismatch.
    - Every `_SCHEDULE_FIELDS` name is nested under `campaignSchedule`
      (`assemble_campaign`'s own read of the identical shape), never a
      top-level key at all — `timezone`/`days`/`start`/`end` each read
      `None` off the raw body's top level, unconditionally, whatever the
      write actually landed as. Read the SAME alternate spellings
      `assemble_campaign` already tolerates (`tz`, `days_of_the_week`,
      `startHour`, `endHour`) so this translator never disagrees with the
      one place `Campaign.schedule` is actually built from.

    Every other field (`name`, the three `exclude*` boolean flags) is
    assumed to read back under its own write-side name, unverified against
    a live sample beyond `name` itself — the same "only what's confirmed
    gets special-cased" posture the two aliases above exist to fix, not a
    claim that these are settled either."""
    if field == "listId":
        return raw.get("linkedInUserListId")
    if field in _SCHEDULE_FIELDS:
        sched = raw.get("campaignSchedule") or raw.get("schedule")
        if not isinstance(sched, dict):
            return None
        if field == "timezone":
            return sched.get("timezone") or sched.get("tz")
        if field == "days":
            return sched.get("days") or sched.get("days_of_the_week")
        if field == "start":
            return sched.get("start") or sched.get("startHour")
        if field == "end":
            return sched.get("end") or sched.get("endHour")
        if field == "schedule":
            return sched
    return raw.get(field)


def to_event(payload: dict, headers: dict | None = None) -> Event | None:
    """PURE: the four HeyReach events with a `SEND_EVENT_MAP` entry,
    normalised into our `Event` shape. The incoming name is run through
    `HEYREACH_EVENT_ALIASES` first, so either the August-guessed spelling
    or HeyReach's real delivered enum name
    (`LEAD_AUTO_TAGGED_INTERESTED`/`_NOT_INTERESTED`) resolves the same
    way. Returns `None` for anything in `HEYREACH_IGNORED`, for any event
    not in `HEYREACH_EVENTS` (after aliasing), and for any `HEYREACH_EVENTS`
    member with no `SEND_EVENT_MAP` entry (connection_request_sent/accepted,
    message_sent, inmail_sent, inmail_reply_received, lead_tag_updated) —
    see `normalise_event`'s docstring for why that narrowing is correct
    rather than a gap."""
    name = str(payload.get("event_type") or payload.get("event")
              or payload.get("type") or "").strip().lower()
    # Registered UPPERCASE, documented lowercase, and the live-delivered
    # enum name for the two auto-tag events differs from the August-guessed
    # spelling `HEYREACH_EVENTS`/`SEND_EVENT_MAP` are keyed on — normalise
    # onto the August spelling here, same as `events.handle_heyreach` does,
    # so a real delivery is never dropped for using the real name.
    name = HEYREACH_EVENT_ALIASES.get(name, name)
    if name in HEYREACH_IGNORED or name not in HEYREACH_EVENTS:
        return None
    our_name = SEND_EVENT_MAP.get(name)
    if our_name is None:
        return None

    lead = payload.get("lead") or {}
    email = (lead.get("email_address") or lead.get("email")) if isinstance(lead, dict) else None

    campaign = payload.get("campaign")
    cid = campaign.get("id") if isinstance(campaign, dict) else payload.get("campaign_id")
    campaign_id = str(cid) if cid is not None else None

    event_id = payload.get("correlation_id") or payload.get("correlationId")

    interest = None
    if name == "lead_auto_tagged_positive":
        interest = "Interested"
    elif name == "lead_auto_tagged_negative":
        interest = "Not interested"

    return Event(name=our_name, email=email or None, campaign_id=campaign_id,
                event_id=event_id, interest=interest, raw=payload)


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


# ══════════════════════════════════════════════════════════════════ the client

class HeyReachProvider:
    """The whole `SendingProvider` surface against HeyReach. Same dry-run
    posture as `SmartleadProvider`/`InstantlyProvider`: reads run in dry
    run too; only writes are gated on `dry_run or not self.api_key`."""

    name = "heyreach"

    def __init__(self, api_key: str | None = None, dry_run: bool = True, logger=None,
                base_url: str = HEYREACH_BASE, max_retries: int = 6,
                sleep=time.sleep, clock=time.monotonic) -> None:
        # `is not None`, not `or`: an explicit empty string means "no key,
        # don't fall back to the environment" — this is what keeps a
        # no-network test honest even when HEYREACH_API_KEY is set in the
        # shell (the same trap smartlead.py's __init__ documents).
        self.api_key = api_key if api_key is not None else os.environ.get("HEYREACH_API_KEY")
        self.dry_run = dry_run
        self.logger = logger
        self.base_url = base_url
        self.max_retries = max_retries
        self._sleep = sleep
        self._clock = clock
        self.pushes_skipped = 0
        self.reactivations = 0
        self._campaign_cache: dict[str, Campaign | None] = {}
        self._accounts_cache: dict[str, Account] | None = None
        self._seats_by_campaign: dict[str, list[int]] = {}
        # Confirmed finding: a LOCAL `rr = 0` inside `add_leads` reset the
        # round robin on every call. `dispatch.py` pushes one lead per
        # call (`add_lead` -> `add_leads(cid, [lead])`), so every push
        # started back at `seats[0]` — every LinkedIn lead paired with the
        # same seat, forever. This cursor lives on the INSTANCE, keyed by
        # `str(cid)` (same keying as `_seats_by_campaign`/`seat_ids`), so
        # it survives across separate `add_lead`/`add_leads` calls on the
        # same provider instance and actually rotates.
        self._rr_cursor: dict[str, int] = {}
        self._rate_limit_headers: list[dict] = []
        self._sequence_body_shape: str | None = None
        self._holding_body_shape: str | None = None
        self._last_request_at: float | None = None

    # ─────────────────────────────────────────────────────────── transport

    def _throttle(self) -> None:
        """Sleeps so consecutive requests from this instance are at least
        `60 / HEYREACH_RATE_LIMIT_PER_MIN` seconds apart, using `self._clock`/
        `self._sleep` (never the bare `time` module) so a test can drive
        this with fakes. The env override is read fresh on every call so a
        test can flip it mid-run."""
        try:
            limit = int(os.environ.get("HEYREACH_RATE_LIMIT_PER_MIN") or HEYREACH_RATE_LIMIT_PER_MIN)
        except ValueError:
            limit = HEYREACH_RATE_LIMIT_PER_MIN
        if limit <= 0:
            return
        min_interval = 60.0 / limit
        now = self._clock()
        if self._last_request_at is not None:
            wait = min_interval - (now - self._last_request_at)
            if wait > 0:
                self._sleep(wait)
                now = self._clock()
        self._last_request_at = now

    def _record_rate_limit_headers(self, headers) -> None:
        if not headers:
            return
        found = {k: v for k, v in dict(headers).items()
                if str(k).lower().startswith("x-ratelimit") or str(k).lower() == "retry-after"}
        if found:
            self._rate_limit_headers.append(found)

    def _request(self, method: str, path: str, body: dict | None = None,
                params: dict | None = None):
        """One HTTP call. Auth is the `X-API-KEY` HEADER — never a query
        param. Calls `_throttle()` first. Retries on 429 ONLY, honouring an
        integer `Retry-After`, else `0.5 * 2**attempt`, up to `max_retries`.
        Every other `HTTPError` raises `HeyReachError` naming only the
        method/path/status/body-prefix — the header dict (which would
        never actually carry the key, but is kept out on principle) is
        NEVER included. Records any `x-ratelimit*`/`retry-after` response
        header on both the success and the error path. Returns the parsed
        JSON — a dict OR a bare list."""
        self._throttle()
        query = urllib.parse.urlencode(params) if params else ""
        url = self.base_url + path + (("?" + query) if query else "")
        headers = {"X-API-KEY": self.api_key, "User-Agent": USER_AGENT, "Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()

        attempt = 0
        while True:
            req = urllib.request.Request(url, method=method, data=data, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    self._record_rate_limit_headers(r.headers)
                    raw = r.read()
                    return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as e:
                self._record_rate_limit_headers(getattr(e, "headers", None))
                if e.code == 429 and attempt < self.max_retries:
                    retry_after = _retry_after_seconds(e.headers)
                    wait = retry_after if retry_after is not None else 0.5 * (2 ** attempt)
                    self._sleep(wait)
                    attempt += 1
                    continue
                raise HeyReachError(
                    f"heyreach {method} {redact(url)} -> {e.code}: "
                    f"{e.read()[:300].decode(errors='replace')}"
                ) from None

    def _get_404_none(self, path: str, params: dict | None = None):
        try:
            return self._request("GET", path, params=params)
        except HeyReachError as e:
            if "-> 404" in str(e):
                return None
            raise

    def _warn(self, message: str) -> None:
        if callable(self.logger):
            self.logger(message)
        else:
            print(f"[heyreach] {message}", file=sys.stderr)

    # ─────────────────────────────────────────────────────────── campaigns

    def campaign(self, cid) -> Campaign | None:
        """Cached per instance keyed by `str(cid)`. `GET
        /campaign/GetById?campaignId=` (404 -> `None`) plus `GET
        /campaign/GetCampaignSequence?campaignId=` (any error -> tree
        `None`, never fatal — a campaign with a broken/missing sequence
        read is still a real campaign)."""
        if cid is None:
            return None
        key = str(cid)
        if key in self._campaign_cache:
            return self._campaign_cache[key]
        if not self.api_key:
            return None

        camp = self._get_404_none("/campaign/GetById", params={"campaignId": key})
        if camp is None:
            self._campaign_cache[key] = None
            return None

        try:
            tree = self._request("GET", "/campaign/GetCampaignSequence", params={"campaignId": key})
        except HeyReachError:
            tree = None

        result = assemble_campaign(camp, tree, self.accounts())
        self._campaign_cache[key] = result
        return result

    def invalidate(self, cid: str | None = None) -> None:
        if cid is None:
            self._campaign_cache.clear()
        else:
            self._campaign_cache.pop(str(cid), None)

    def campaigns(self) -> list[Campaign]:
        """`POST /campaign/GetAll`, offset/limit paged until a short page.
        Rows are assembled with `tree=None` — the list endpoint carries no
        sequence, and inventing one would be a lie (smartlead precedent)."""
        if not self.api_key:
            return []
        out: list[Campaign] = []
        seats = self.accounts()
        limit = 100
        offset = 0
        seen: set[int] = set()
        while True:
            if offset in seen:
                break
            seen.add(offset)
            resp = self._request("POST", "/campaign/GetAll", {"offset": offset, "limit": limit})
            rows = resp.get("items") if isinstance(resp, dict) else resp
            rows = rows or []
            out.extend(assemble_campaign(row, None, seats) for row in rows)
            if not rows or len(rows) < limit:
                break
            offset += limit
        return out

    def create_campaign(self, name: str, config: dict) -> Campaign:
        """Refuses `len(name) > HEYREACH_NAME_MAX` BEFORE any network call —
        never truncated, `campaign_reconcile` matches by exact name. Dry
        run or no key returns an unpersisted `Campaign` carrying `config`
        on `.raw`. Live: `POST /campaign/Create` with `{"name": name}` plus,
        only when present in `config`, `listId` (`config["list_id"]`),
        `LinkedInAccountIds` (`config["account_ids"]`) and
        `campaignSchedule` (`config["schedule"]`).

        **`LinkedInAccountIds` is REQUIRED by the live API, not optional —
        live-confirmed 2026-09-17** (`tools/ingest/runs/2026-09-17-wpl1-smoke-write.json`,
        reproduced twice): an empty `config` 400s
        `{"LinkedInAccountIds": ["The LinkedInAccountIds field is
        required."]}`. The field is sent under the API's own spelling now
        (it was `accountIds`, which the API was never asking for — two
        distinct defects, both fixed here) but this method still only
        sends it when `config["account_ids"]` is present, exactly as
        before: whether to default to a known seat when the caller
        supplies none, versus requiring every caller to pass one
        explicitly, is Luka's call (open issue, `tools/ingest/CLAUDE.md`'s
        "Live finding" note under WPL1) — not guessed at here. A caller
        that omits `account_ids` still gets the same live 400 today,
        surfaced as `HeyReachError` off the network call rather than
        papered over with an invented seat id.

        Created DRAFT; `StartCampaign` is a separate call and this method
        NEVER starts anything. Reads the campaign back; collects
        `problems` for every field that did not verify (name mismatch, a
        sequence write mismatch when `config["steps"]`/`config["sequence"]`
        was given, seats missing when `config["account_ids"]` was given)
        and raises `HeyReachCreateIncomplete` at the end — never a bare
        failure, and `campaign_id` is always carried so a caller can clean
        up."""
        if len(name) > HEYREACH_NAME_MAX:
            raise HeyReachError(
                f"create_campaign: name {name!r} is {len(name)} characters, "
                f"over the {HEYREACH_NAME_MAX}-character HeyReach cap — "
                f"never truncated"
            )
        if self.dry_run or not self.api_key:
            return Campaign(id="", name=name, raw={"dry_run": True, "config": config})

        body: dict = {"name": name}
        if "list_id" in config:
            body["listId"] = config["list_id"]
        if "account_ids" in config:
            # HeyReach's own spelling, confirmed by the live 400 this field
            # name used to trigger unconditionally: "LinkedInAccountIds",
            # never "accountIds" — see this method's docstring.
            body["LinkedInAccountIds"] = list(config["account_ids"])
        if "schedule" in config:
            body["campaignSchedule"] = config["schedule"]

        created = self._request("POST", "/campaign/Create", body)
        cid = str((created or {}).get("id") or "")
        if not cid:
            raise HeyReachError("heyreach campaign create returned no id")

        problems: list[str] = []
        try:
            after = self.campaign(cid)
            if after is None or after.name != name:
                problems.append(
                    f"name did not verify (wanted {name!r}, got "
                    f"{after.name if after else None!r})"
                )

            seq_cfg = config.get("steps") or config.get("sequence")
            if seq_cfg:
                try:
                    seq_to_write = seq_cfg if isinstance(seq_cfg, LinkedInSequence) \
                        else sequence_from_steps(list(seq_cfg))
                    self.set_sequence(cid, seq_to_write)
                except HeyReachError as e:
                    problems.append(f"sequence write did not verify: {e}")

            account_ids = config.get("account_ids")
            if account_ids:
                self.invalidate(cid)
                after = self.campaign(cid)
                assigned = {str(a) for a in ((after.raw.get("campaignAccountIds") if after else None) or [])}
                wanted = {str(a) for a in account_ids}
                missing = wanted - assigned
                if missing:
                    problems.append(f"seats missing on read-back: {', '.join(sorted(missing))}")
        finally:
            self.invalidate(cid)

        if problems:
            raise HeyReachCreateIncomplete(cid, problems)
        return self.campaign(cid)

    def rename_campaign(self, cid, name: str) -> dict:
        if len(name) > HEYREACH_NAME_MAX:
            raise HeyReachError(
                f"rename_campaign: name {name!r} is {len(name)} characters, "
                f"over the {HEYREACH_NAME_MAX}-character HeyReach cap"
            )
        if self.dry_run or not self.api_key:
            return {"dry_run": True, "id": cid, "patch": {"name": name}}

        # Routed through `_edit_and_recover`, exactly like `update_campaign`
        # — a bare `UpdateSettings` here used to skip BOTH of that method's
        # recoveries: a live IN_PROGRESS/STARTING campaign would accept the
        # rename unpaused (fine for HeyReach, but inconsistent), and a
        # SCHEDULED campaign (a legitimate `activate()` outcome outside the
        # sending window) would be silently reverted to DRAFT by the edit
        # and NEVER re-`StartCampaign`ed — the exact "any PATCH pauses an
        # active campaign" hazard already burned once on Instantly.
        def do_edit() -> None:
            self._request("POST", "/campaign/UpdateSettings", {"campaignId": int(cid), "name": name})

        self._edit_and_recover(cid, do_edit)
        self.invalidate(cid)
        after = self.campaign(cid)
        if after is None or after.name != name:
            raise HeyReachError(
                f"heyreach rename did not verify (wanted {name!r}, got "
                f"{after.name if after else None!r})"
            )
        return {"id": str(cid), "name": name}

    def _edit_and_recover(self, cid, do_edit) -> None:
        """Only DRAFT/SCHEDULED/PAUSED campaigns accept
        UpdateSettings/UpdateSchedule, and an edit on a SCHEDULED campaign
        reverts it to DRAFT — TWO DIFFERENT side effects, requiring two
        different recoveries, not one:

        - any edit on a campaign our own normalised status reads as
          `active` (covers both HeyReach's STARTING and IN_PROGRESS) is
          wrapped pause -> edit -> ALWAYS resume in a `finally`, counting
          `reactivations` — a campaign this method paused must never be
          left paused because the edit failed.
        - a campaign whose RAW status is `SCHEDULED` normalises to our own
          `draft` word (`HEYREACH_STATUS`), not `active` — so checking only
          the normalised status here would silently skip this branch
          entirely for exactly the campaign this docstring's own opening
          sentence warns about. No PAUSE is needed first (SCHEDULED already
          accepts the edit directly), but the edit's own side effect still
          needs undoing afterward: `StartCampaign` again, the same call
          `activate()` uses and whose own docstring notes "a start outside
          the sending window legitimately reads SCHEDULED" — this is that
          exact mechanism, run in reverse, to restore the schedule the edit
          just knocked back to DRAFT.

        Both branches ALWAYS run their recovery in the `finally`, re-raise
        the edit's own exception AFTERWARD, and count `reactivations` —
        the same "recovery is unconditional, don't guess whether it's
        needed" posture. Pause/Resume/StartCampaign here are
        third-party-documented only (research §3e), not confirmed against
        HeyReach's own docs."""
        campaign = self.campaign(cid)
        normalised = campaign.status if campaign else None
        raw_status = str((campaign.raw.get("status") if campaign else "") or "").strip().upper()
        was_active = normalised == "active"
        was_scheduled = (not was_active) and raw_status == "SCHEDULED"
        if was_active:
            self._request("POST", "/campaign/PauseCampaign", {"campaignId": int(cid)})
        edit_exc: Exception | None = None
        try:
            do_edit()
        except Exception as e:
            edit_exc = e
        finally:
            if was_active:
                self._request("POST", "/campaign/ResumeCampaign", {"campaignId": int(cid)})
                self.reactivations += 1
            elif was_scheduled:
                self._request("POST", "/campaign/StartCampaign", {"campaignId": int(cid)})
                self.reactivations += 1
        if edit_exc is not None:
            raise edit_exc

    def update_campaign(self, cid, patch: dict) -> dict:
        # FIRST LINE, non-negotiable, mirroring every other provider:
        if "status" in patch:
            raise ValueError(
                "update_campaign refuses a 'status' key: activate() is the "
                "only status write in this module"
            )
        buckets = route_patch(patch)
        if self.dry_run or not self.api_key:
            return {"dry_run": True, "id": cid, "patch": patch, "buckets": buckets}

        def do_edit() -> None:
            if buckets["settings"]:
                self._request("POST", "/campaign/UpdateSettings",
                              {"campaignId": int(cid), **buckets["settings"]})
            if buckets["schedule"]:
                self._request("POST", "/campaign/UpdateSchedule",
                              {"campaignId": int(cid), **buckets["schedule"]})

        self._edit_and_recover(cid, do_edit)
        self.invalidate(cid)
        after = self.campaign(cid)
        after_raw = (after.raw if after else {}) or {}
        unverified: list[str] = []
        for field, desired in {**buckets["settings"], **buckets["schedule"]}.items():
            if not _write_verified(desired, _read_back_value(after_raw, field)):
                unverified.append(field)
        # Unlike smartlead's own update_campaign (which returns an
        # "unverified" list for the caller to inspect), this method RAISES
        # on a mismatch — the design's own instruction for this method,
        # distinct from the smartlead precedent it otherwise mirrors: a
        # write that silently didn't take on a campaign this method just
        # paused-and-resumed must not read as success to a caller.
        if unverified:
            raise HeyReachError(
                f"update_campaign: field(s) did not verify on read-back for "
                f"campaign {cid}: {', '.join(unverified)}"
            )
        return {"id": str(cid), "applied": buckets, "unverified": []}

    def activate(self, cid) -> None:
        """The ONLY status write in this module. Dry run or no key: no
        request at all. Live: `POST /campaign/StartCampaign`, then a
        read-back that accepts a normalised status of `active`, OR a raw
        vendor status in `{"STARTING", "IN_PROGRESS", "SCHEDULED"}` (a
        start outside the sending window legitimately reads SCHEDULED,
        which our own `HEYREACH_STATUS` maps to "draft" — so the raw word
        has to be checked here too, not just the normalised one). Anything
        else (still DRAFT, or FAILED) raises."""
        if self.dry_run or not self.api_key:
            return
        self._request("POST", "/campaign/StartCampaign", {"campaignId": int(cid)})
        self.invalidate(cid)
        after = self.campaign(cid)
        normalised = after.status if after else "unknown"
        raw_status = str((after.raw.get("status") if after else "") or "").strip().upper()
        if normalised == "active" or raw_status in ("STARTING", "IN_PROGRESS", "SCHEDULED"):
            return
        raise HeyReachError(
            f"heyreach activate: campaign {cid} still reads "
            f"{raw_status or normalised!r} after StartCampaign"
        )

    def pause_campaign(self, cid) -> None:
        """Extension method, NOT on the shared Protocol."""
        if self.dry_run or not self.api_key:
            return
        self._request("POST", "/campaign/PauseCampaign", {"campaignId": int(cid)})
        self.invalidate(cid)

    # ─────────────────────────────────────────────────────────── sequences

    @staticmethod
    def _sequence_body(shape: str, cid, tree: dict) -> dict:
        if shape == "sequence":
            return {"campaignId": int(cid), "sequence": tree}
        if shape == "campaignSequence":
            return {"campaignId": int(cid), "campaignSequence": tree}
        if shape == "sequence.rootNode":
            return {"campaignId": int(cid), "sequence": {"rootNode": tree}}
        raise ValueError(f"_sequence_body: unknown shape {shape!r}")

    def set_sequence(self, cid, steps) -> None:
        """Accepts `list[Step] | LinkedInSequence`. Dry run or no key:
        return without a request (the tree is still built and validated,
        so a bad sequence still raises even in dry run).

        Live: `POST /campaign/UpdateSequence`. The write shape is
        UNVERIFIED (design risk #1) — tries `_SEQUENCE_SHAPES` in order,
        and for EACH shape that doesn't raise, immediately does the
        `GET /campaign/GetCampaignSequence` + `_flatten_for_compare`
        read-back before trusting it. Only a shape whose read-back
        actually MATCHES is remembered on `self._sequence_body_shape`
        (so the smoke report can persist it and every later call in this
        instance skips straight to the shape that worked) — a shape that
        2xx'd but is a no-op or wrote the wrong tree (ASP.NET model
        binding silently ignores an unrecognised body property rather
        than 400ing) is NEVER pinned. Confirmed finding this fixes: the
        old code committed `self._sequence_body_shape` right after the
        POST didn't raise, BEFORE the read-back ran at all — a 2xx-no-op
        on shape 1 pinned shape 1 forever, and shapes 2/3 were never
        tried again on ANY later call in this instance, even though the
        mismatch this same call raised proved shape 1 was wrong.

        A mismatch on one shape now falls through to the next untried
        shape instead of raising immediately; only once every candidate
        shape has been tried (write raised, or write succeeded but the
        read-back didn't match) does this raise — the last mismatch seen,
        if there was one, else the last request exception."""
        seq = steps if isinstance(steps, LinkedInSequence) else sequence_from_steps(list(steps))
        tree = build_sequence_tree(seq)
        if self.dry_run or not self.api_key:
            return

        shapes = (self._sequence_body_shape,) if self._sequence_body_shape else _SEQUENCE_SHAPES
        sent_flat = _flatten_for_compare(seq)
        last_exc: Exception | None = None
        last_mismatch: HeyReachSequenceMismatch | None = None
        for shape in shapes:
            try:
                self._request("POST", "/campaign/UpdateSequence", self._sequence_body(shape, cid, tree))
            except HeyReachError as e:
                last_exc = e
                continue

            self.invalidate(cid)
            got = self.get_sequence(cid)
            got_flat = _flatten_for_compare(got) if got is not None else None
            if sent_flat == got_flat:
                self._sequence_body_shape = shape
                return
            last_mismatch = HeyReachSequenceMismatch(sent=sent_flat, read_back=got_flat)

        if last_mismatch is not None:
            raise last_mismatch
        raise last_exc or HeyReachError("set_sequence: no body shape was accepted")

    def get_sequence(self, cid) -> LinkedInSequence | None:
        """Extension method, the read half of `set_sequence` — lets a
        caller verify a sequence without a write."""
        if not self.api_key:
            return None
        tree = self._request("GET", "/campaign/GetCampaignSequence", params={"campaignId": int(cid)})
        return read_sequence_tree(tree)

    # ─────────────────────────────────────────────────────────── accounts

    def accounts(self) -> dict[str, Account]:
        """`POST /li_account/GetAll`, offset/limit paged, cached once per
        instance. Key: the seat's lowercased `emailAddress` when present,
        else lowercased `profileUrl`, else `f"heyreach:{id}"`.
        `daily_limit` is always 0 — no per-day numeric limit field exists
        on the account object (research §2b); the 40/seat/day rate is the
        planner's business (WPL2), never invented here. Returns `{}`
        honestly when the endpoint returns 0 items, which it does today
        (research §3): this method never synthesises seat 210622 from the
        campaign object just because it's known to exist elsewhere."""
        if self._accounts_cache is not None:
            return self._accounts_cache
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
            resp = self._request("POST", "/li_account/GetAll", {"offset": offset, "limit": limit})
            rows = resp.get("items") if isinstance(resp, dict) else resp
            rows = rows or []
            for raw in rows:
                email = (raw.get("emailAddress") or "").strip().lower()
                profile = (raw.get("profileUrl") or "").strip().lower()
                seat_id = raw.get("id")
                key = email or profile or f"heyreach:{seat_id}"
                first, last = raw.get("firstName"), raw.get("lastName")
                from_name = " ".join(x for x in (first, last) if x).strip() or None
                out[key] = Account(
                    email=key, from_name=from_name,
                    healthy=bool(raw.get("authIsValid")),
                    daily_limit=0, warmed=False, bcc=(), raw=raw,
                )
            if not rows or len(rows) < limit:
                break
            offset += limit
        self._accounts_cache = out
        return out

    def assign_accounts(self, cid, emails: list[str]) -> None:
        """Accepts emails OR raw numeric seat ids (str or int), because
        `li_account/GetAll` returns empty today while seat 210622
        demonstrably exists (research §3): an all-digits entry is used as
        an id verbatim; anything else is resolved through `accounts()` and
        an unresolved address raises `ValueError` listing every unresolved
        one (smartlead precedent). Dry run or no key: resolve and return
        without writing. A purely-numeric `emails` list never touches
        `accounts()` at all — no network for the common case (a caller
        that already knows the seat ids) even before the dry-run/no-key
        check below is reached."""
        needs_fleet = any(not str(entry).strip().isdigit() for entry in emails)
        fleet = self.accounts() if needs_fleet else {}
        ids: list[int] = []
        unresolved: list = []
        for entry in emails:
            token = str(entry).strip()
            if token.isdigit():
                ids.append(int(token))
                continue
            acct = fleet.get(token.lower())
            seat_id = acct.raw.get("id") if acct else None
            if seat_id is None:
                unresolved.append(entry)
            else:
                ids.append(int(seat_id))
        if unresolved:
            raise ValueError(f"assign_accounts: unresolved seat(s): {', '.join(map(str, unresolved))}")
        if self.dry_run or not self.api_key:
            return
        self._request("POST", "/campaign/UpdateAccounts", {"campaignId": int(cid), "accountIds": ids})
        self.invalidate(cid)
        after = self.campaign(cid)
        got = {str(a) for a in ((after.raw.get("campaignAccountIds") if after else None) or [])}
        missing = [str(i) for i in ids if str(i) not in got]
        if missing:
            raise HeyReachError(f"assign_accounts: id(s) not present on read-back: {', '.join(missing)}")
        self._seats_by_campaign[str(cid)] = ids

    def seat_ids(self, cid) -> list[int]:
        """Extension method: the campaign's assigned seat ids, cached per
        `cid`."""
        key = str(cid)
        if key in self._seats_by_campaign:
            return self._seats_by_campaign[key]
        campaign = self.campaign(cid)
        ids = [int(i) for i in ((campaign.raw.get("campaignAccountIds") if campaign else None) or [])]
        self._seats_by_campaign[key] = ids
        return ids

    def _seat_account_by_id(self) -> dict[int, Account]:
        """Id-indexed view of `accounts()` — that method itself keys by
        lowercased email/profile, never id, exactly like
        `assemble_campaign`'s own local `by_id` rebuild does for the same
        reason. Used only by `add_leads`, only when at least one lead
        actually needs a seat's first name resolved for
        `sender_first_name` — never called on a batch where every lead
        already carries one."""
        out: dict[int, Account] = {}
        for acct in self.accounts().values():
            raw_id = acct.raw.get("id")
            if raw_id is not None:
                out[int(raw_id)] = acct
        return out

    # ─────────────────────────────────────────────────────────────── leads

    def add_lead(self, cid, lead: dict) -> bool:
        """`AddLeadsToCampaignV2` reports outcomes in a 200 body
        (`addedLeadsCount`/`updatedLeadsCount`/`failedLeadsCount`, research
        §4c), never as an HTTP error — so `dispatch.py`'s rollback, which
        triggers ONLY on an exception (`PushFailed`), would never fire on a
        push HeyReach silently reports as failed if this method just
        returned `False`, exactly like every other write method in this
        class already does (`update_campaign`, `set_sequence`, `activate`,
        the create-campaign read-backs). A `failedLeadsCount > 0` — or a
        batch that reports zero adds AND zero failures, e.g. an exclusion
        flag silently dropping the lead — RAISES `HeyReachError` instead of
        returning `False`, so the enrollment row `dispatch.py` already
        wrote gets rolled back rather than lying `outcome: Active` for a
        lead that was never actually pushed."""
        result = self.add_leads(cid, [lead])
        if result.get("dry_run"):
            return True
        total = result["added"] + result["updated"] + result["failed"]
        if result["failed"] != 0 or total == 0:
            raise HeyReachError(
                f"heyreach add_lead: campaign {cid} reported "
                f"added={result['added']} updated={result['updated']} "
                f"failed={result['failed']} for this lead"
            )
        return True

    def add_leads(self, cid, leads: list[dict]) -> dict:
        """Batches `LEAD_BATCH_MAX` (100) per `POST
        /campaign/AddLeadsToCampaignV2` call. Seat pairing: `lead["sender_id"]`
        when present; otherwise round-robin over `seat_ids(cid)`; raises
        `HeyReachError` when the campaign has no assigned seat at all. The
        round-robin cursor lives on `self._rr_cursor[str(cid)]`, NOT a local
        — `dispatch.py` pushes one lead per call (`add_lead` ->
        `add_leads(cid, [lead])`), so a local cursor reset to seats[0] on
        every single push, pairing every LinkedIn lead with the same seat
        forever (confirmed finding). The persisted cursor makes repeated
        `add_lead` calls on the same campaign actually alternate seats.

        HARD INVARIANT: a lead carrying a `sender_first_name` custom field
        but NO `sender_id` raises `HeyReachError` — the copy is already
        signed by a named seat, and silently round-robining it to the
        other seat would send a message signed by the wrong person.

        `sender_first_name` is filled onto every OTHER lead, from the seat
        it actually pairs with (`_fill_sender_first_name`) — the other
        half of the "each seat signs as itself" contract `dispatch.py`
        deliberately leaves to this module (its own docstring: "filled
        from the seat pairing at push time"). `accounts()` (and therefore
        one live `li_account/GetAll` call) is reached ONLY when at least
        one lead in the batch actually needs a name resolved — a batch
        where every lead already carries its own `sender_first_name`
        never triggers it.

        Dry run or no key: `pushes_skipped += len(leads)`, returns
        `{"added": 0, "updated": 0, "failed": 0, "batches": <n>,
        "dry_run": True}` WITHOUT a request."""
        if self.dry_run or not self.api_key:
            self.pushes_skipped += len(leads)
            return {"added": 0, "updated": 0, "failed": 0, "batches": 0, "dry_run": True}

        # Build every payload and check the sender_first_name guard BEFORE
        # any network call — a batch where every lead already carries its
        # own sender_id never needs `seat_ids(cid)` (itself a `campaign()`
        # fetch) at all.
        prepared: list[tuple[int | None, dict]] = []
        needs_seats = False
        for lead in leads:
            payload = lead_payload(lead)
            sender_id = lead.get("sender_id")
            custom = lead.get("custom_variables") or lead.get("custom_fields") or {}
            if sender_id is None and custom.get("sender_first_name"):
                raise HeyReachError(
                    "add_leads: lead carries a sender_first_name custom field "
                    "with no sender_id — the copy is already signed by a named "
                    "seat and round-robining it to another seat would send a "
                    "message signed by the wrong person"
                )
            if sender_id is None:
                needs_seats = True
            prepared.append((int(sender_id) if sender_id is not None else None, payload))

        seats = self.seat_ids(cid) if needs_seats else []
        needs_names = any(
            not any(f.get("name") == "sender_first_name" for f in (payload.get("customUserFields") or []))
            for _, payload in prepared
        )
        by_id = self._seat_account_by_id() if needs_names else {}
        pairs: list[dict] = []
        rr_key = str(cid)
        rr = self._rr_cursor.get(rr_key, 0)
        for sender_id, payload in prepared:
            if sender_id is not None:
                seat = sender_id
            else:
                if not seats:
                    raise HeyReachError(f"campaign {cid} has no assigned sender seat")
                seat = seats[rr % len(seats)]
                rr += 1
            _fill_sender_first_name(payload, seat, by_id)
            pairs.append({"linkedInAccountId": seat, "lead": payload})
        self._rr_cursor[rr_key] = rr

        added = updated = failed = 0
        batches = 0
        for i in range(0, len(pairs), LEAD_BATCH_MAX):
            chunk = pairs[i:i + LEAD_BATCH_MAX]
            resp = self._request("POST", "/campaign/AddLeadsToCampaignV2",
                                 {"campaignId": int(cid), "accountLeadPairs": chunk})
            resp = resp or {}
            added += resp.get("addedLeadsCount") or 0
            updated += resp.get("updatedLeadsCount") or 0
            failed += resp.get("failedLeadsCount") or 0
            batches += 1
        return {"added": added, "updated": updated, "failed": failed, "batches": batches}

    def campaigns_holding(self, profile_urls: list[str]) -> dict[str, set[str]]:
        """HeyReach's identity model is the PROFILE URL, not email. The
        shared `SendingProvider` Protocol names this parameter `emails`;
        the method name is kept for Protocol compatibility but the
        parameter is renamed here, loudly, because a caller must pass
        Attio's `linkedin` values — never email addresses.

        One `POST /campaign/GetCampaignsForLead` per unique URL (no batch
        exists). Body shape is UNVERIFIED: tries `_HOLDING_SHAPES` in order,
        remembering the winner on `self._holding_body_shape`. Keys of the
        returned dict are the URL strings AS GIVEN — never canonicalised.
        The parser (`_campaign_ids_from_holding`) is lenient and never
        assumes a single-campaign response is complete. Omits a URL with
        no membership. Returns `{}` with no key."""
        if not self.api_key:
            return {}
        out: dict[str, set[str]] = {}
        unique = list(dict.fromkeys(u for u in profile_urls if u))
        for url in unique:
            shapes = (self._holding_body_shape,) if self._holding_body_shape else _HOLDING_SHAPES
            resp = None
            won: str | None = None
            last_exc: Exception | None = None
            for shape in shapes:
                body = {"profileUrl": url} if shape == "profileUrl" else {"linkedInProfileUrl": url}
                try:
                    resp = self._request("POST", "/campaign/GetCampaignsForLead", body)
                    won = shape
                    break
                except HeyReachError as e:
                    last_exc = e
            if won is None:
                raise last_exc or HeyReachError("campaigns_holding: no body shape was accepted")
            self._holding_body_shape = won
            ids = _campaign_ids_from_holding(resp)
            if ids:
                out[url] = ids
        return out

    def _find_lead_member_id(self, cid, profile_url: str):
        target = profile_url.strip().lower()
        limit = 100
        offset = 0
        seen: set[int] = set()
        while True:
            if offset in seen:
                break
            seen.add(offset)
            resp = self._request("POST", "/campaign/GetLeadsFromCampaign",
                                 {"campaignId": int(cid), "offset": offset, "limit": limit})
            rows = resp.get("items") if isinstance(resp, dict) else resp
            rows = rows or []
            for row in rows:
                if str(row.get("profileUrl") or "").strip().lower() == target:
                    return row.get("leadMemberId")
            if not rows or len(rows) < limit:
                break
            offset += limit
        return None

    def pause_lead(self, cid, ident) -> bool:
        """`ident` is a HeyReach `leadMemberId` when all-digits, else a
        profile URL resolved through a paged
        `POST /campaign/GetLeadsFromCampaign` (matched case-insensitively
        on `profileUrl`); returns `False` when it cannot be resolved. Live
        call: `POST /campaign/StopLeadInCampaign`. Dry run or no key:
        returns `True` without a request. Third-party-documented only
        (research §4e) — not independently live-verified."""
        if self.dry_run or not self.api_key:
            return True
        token = str(ident).strip()
        if token.isdigit():
            lead_member_id = int(token)
        else:
            lead_member_id = self._find_lead_member_id(cid, token)
            if lead_member_id is None:
                return False
        self._request("POST", "/campaign/StopLeadInCampaign",
                      {"campaignId": int(cid), "leadMemberId": lead_member_id})
        return True

    def unsubscribe_lead(self, ident) -> bool:
        """ALWAYS returns `False` and NEVER makes a request.

        HeyReach publishes no workspace-wide suppression endpoint — its
        model is per-campaign `StopLeadInCampaign`, not a global "block
        forever" call. The durable do-not-contact record is Attio's
        `do_not_contact`, which pre-flight already reads, so nothing is
        lost. `HEYREACH_UNSUBSCRIBE_SUPPORTED = False` exists so a caller
        can assert the fact rather than rediscover it. This method never
        raises — a raise here would be a live-path landmine for any future
        caller that expects the Protocol's own "returns bool" contract."""
        return False

    # ────────────────────────────────────────────────────────── analytics

    def analytics(self) -> list[dict]:
        """One `POST /stats/GetOverallStats` per campaign id — the
        endpoint 400s without `campaignIds` and returns a single aggregate
        `overallStats`, so per-campaign rows need per-campaign calls (8
        campaigns today, 8 calls). Correctness over call count, the same
        trade `smartlead.analytics` makes across its own campaign list."""
        if not self.api_key:
            return []
        rows: list[dict] = []
        for campaign in self.campaigns():
            try:
                resp = self._request("POST", "/stats/GetOverallStats",
                                     {"campaignIds": [int(campaign.id)]})
            except HeyReachError:
                continue
            rows.append(analytics_row(campaign, resp or {}))
        return rows

    def lead_cap(self, incoming: int) -> dict | None:
        """ALWAYS returns `None` — no documented workspace or plan-tier
        cap exists anywhere checked. `preflight.fetch_lead_cap` treats a
        clean `None` as "this provider's plan has no ceiling" and returns
        it verbatim, which is exactly right here."""
        return None

    # ─────────────────────────────────────────────────────────── webhooks

    def verify_webhook(self, headers, raw_body) -> bool:
        """ALWAYS `True`. HeyReach signs nothing — no HMAC, no secret,
        confirmed across HeyReach's own Help Center and three receiver
        integrations (research §5d). The `?k=<WEBHOOK_SECRET>` URL token at
        the Vercel proxy is the only real gate, and
        `tools/web-uploader/api/webhook.ts` already treats
        `source=heyreach` that way. Same shape as
        `InstantlyProvider.verify_webhook`."""
        return True

    def normalise_event(self, payload: dict, headers: dict | None = None) -> Event | None:
        """`to_event(payload, headers)`.

        This method is NOT the live ingress path: the Lambda routes
        `source=heyreach` straight to `events.handle_heyreach`
        (events.py:818), already built, already writing the
        `linkedin_activities` rows, the auto-tag branches and the
        `campaign_completed` close, and understanding all ten LinkedIn
        events this email-shaped `Event` cannot express (an outbound/
        inbound activity write has no `Event.name` slot at all).
        `normalise_event` exists only to satisfy the shared `SendingProvider`
        Protocol and to give a caller outside the Lambda the four events
        that do map."""
        return to_event(payload, headers)


# ══════════════════════════════════════════════════════════════════ --smoke CLI
#
# Ten questions against the LIVE HeyReach API, plus — only with
# --smoke-write — exactly one throwaway write: create zz-smoke-<date>,
# write a 4-step sequence, prove the round trip, probe the activate/delete
# paths, then delete it, in a try/finally. THERE IS NO --apply FLAG in this
# module; this is the only write path that exists.

def _run_smoke(label: str | None, smoke_write: bool) -> int:
    from .reasons import HEYREACH_SMOKE_REASONS, HEYREACH_SMOKE_FLAGS  # sibling unit's addition

    api_key = os.environ.get("HEYREACH_API_KEY")
    if not api_key:
        print("HEYREACH_API_KEY is not set. --smoke needs a live key to "
              "resolve the ten open questions. Set it in .env and re-run.",
              file=sys.stderr)
        return 2

    provider = HeyReachProvider(api_key=api_key, dry_run=False)
    ledger = Ledger("heyreach-smoke", vocabulary=HEYREACH_SMOKE_REASONS,
                    flag_vocabulary=HEYREACH_SMOKE_FLAGS)
    questions = ledger.stage("questions")
    writes = ledger.stage("writes")

    qids = [f"q{i}" for i in range(1, 11)]
    questions.arrive(qids)
    smoke_name = f"zz-smoke-{date.today().isoformat()}"
    if smoke_write:
        writes.arrive([smoke_name])

    answers: dict[str, str] = {}
    started = now_iso()

    def record(qid, text, *, unresolved=False, flag=None):
        answers[qid] = text
        if unresolved:
            questions.stop(qid, "heyreach:unresolved", detail=text)
        else:
            questions.pass_on(qid)
        if flag:
            questions.flag(qid, flag, detail=text)

    def not_attempted(qid, why, *, guardrail=False):
        text = f"NOT ATTEMPTED ({why})"
        answers[qid] = text
        questions.stop(qid, "heyreach:not_attempted", detail=why)
        if guardrail:
            questions.flag(qid, "heyreach:guardrail_blocked", detail=why)

    def record_error(qid, exc):
        # Confirmed finding: this used to stop `heyreach:unresolved` — the
        # SAME code `record(..., unresolved=True)` uses when the live API
        # answered but the answer was inconclusive (e.g. a mismatch, or a
        # zero-seats read with no contradiction to point at). Those are
        # different facts: here the probe itself RAISED (a vendor/network
        # error), which says nothing was ever answered at all — exactly the
        # `prep:seat_missing` vs `prep:seat_unreadable` distinction
        # reasons.py's own comment says must be kept apart. `heyreach:
        # api_error` is declared in HEYREACH_SMOKE_REASONS for exactly this
        # case; this was the only place that could ever emit it, and never
        # did.
        text = f"UNKNOWN (api_error: {exc})"
        answers[qid] = text
        questions.stop(qid, "heyreach:api_error", detail=str(exc))

    seats_raw: list = []
    campaigns_snapshot: list[dict] = []
    # Seat id(s) to hand `create_campaign` for the smoke's own throwaway
    # draft. `POST /campaign/Create` REQUIRES `LinkedInAccountIds`
    # (live-confirmed 2026-09-17, see `create_campaign`'s docstring) — an
    # empty config always 400s, seats connected or not, so this is not
    # optional. Preferred source: `accounts()` itself. When that returns 0
    # (today's live gap, research §3 — `li_account/GetAll` empty while a
    # real campaign still names a seat), fall back to the seat id(s) named
    # on any EXISTING campaign's `campaignAccountIds`, the same field q2's
    # own contradiction check reads — a seat can be real and assignable
    # without showing up on the listing endpoint. Only when neither source
    # yields anything does the create call go out with no seat at all,
    # which is then a genuine environment blocker (no seat known by any
    # means), not a code bug.
    known_seat_ids: list[int] = []

    # ── q2: seats ────────────────────────────────────────────────────
    try:
        seats = provider.accounts()
        seats_raw = [
            {"id": a.raw.get("id"), "name": a.from_name, "authIsValid": a.healthy}
            for a in seats.values()
        ]
        known_seat_ids = sorted({
            int(row["id"]) for row in seats_raw if row.get("id") is not None
        })
        campaigns_snapshot_probe = provider.campaigns()
        campaigns_snapshot = [{"id": c.id, "name": c.name, "status": c.status}
                              for c in campaigns_snapshot_probe]
        if not seats:
            contradiction = next(
                (f"li_account/GetAll returned 0 seats, but campaign {c.id} still "
                f"names campaignAccountIds={c.raw.get('campaignAccountIds')}"
                for c in campaigns_snapshot_probe if c.raw.get("campaignAccountIds")),
                None,
            )
            if not known_seat_ids:
                for c in campaigns_snapshot_probe:
                    for sid in (c.raw.get("campaignAccountIds") or []):
                        try:
                            known_seat_ids.append(int(sid))
                        except (TypeError, ValueError):
                            pass
                known_seat_ids = sorted(set(known_seat_ids))
            if contradiction:
                record("q2", contradiction, unresolved=True)
            else:
                record("q2", "0 seats, and no existing campaign names a seat either — "
                             "cannot confirm the li_account/GetAll-vs-campaign contradiction "
                             "this workspace showed on 2026-09-16", unresolved=True)
        else:
            record("q2", f"{len(seats)} seat(s): {seats_raw}")
    except Exception as e:
        record_error("q2", e)

    # ── q3: sequence reader ─────────────────────────────────────────
    try:
        target = next((c for c in campaigns_snapshot if c["id"]), None)
        if target is None:
            not_attempted("q3", "no existing campaign to read a sequence from")
        else:
            raw_tree = provider._request("GET", "/campaign/GetCampaignSequence",
                                         params={"campaignId": int(target["id"])})
            hour_seen = "HOUR" in json.dumps(raw_tree)
            flat = read_sequence_tree(raw_tree)
            if flat is None:
                record("q3", f"campaign {target['id']}: no CONNECTION_REQUEST node found "
                             f"in the sequence tree", unresolved=True)
            else:
                msg_summary = [(s.variants[0].body if s.variants else "", s.delay_after_days)
                              for s in flat.messages]
                record("q3", f"campaign {target['id']}: note={flat.note!r} "
                             f"request_delay_after_days={flat.request_delay_after_days} "
                             f"messages={msg_summary} hour_unit_seen={hour_seen}")
    except Exception as e:
        record_error("q3", e)

    # ── q10: webhooks ────────────────────────────────────────────────
    try:
        resp = provider._request("POST", "/webhooks/GetAllWebhooks", {})
        rows = resp.get("items") if isinstance(resp, dict) else resp
        rows = rows or []
        event_types = sorted({str(r.get("eventType") or "") for r in rows})
        # Live-verified 2026-09-16 (decisions.md 18:26): this workspace's
        # actual registered auto-tag event NAMES are
        # LEAD_AUTO_TAGGED_INTERESTED / LEAD_AUTO_TAGGED_NOT_INTERESTED, not
        # the POSITIVE/NEGATIVE spelling the research doc's summary table
        # uses — checking only POSITIVE/NEGATIVE silently reads a real
        # registration as absent. Both spellings are checked by EXACT
        # eventType match (never substring: "NOT_INTERESTED" contains
        # "INTERESTED", which a naive `"INTERESTED" in x` check would
        # wrongly count as a positive-tag registration too).
        event_types_seen = set(event_types)
        positive_registered = bool(event_types_seen & {"LEAD_AUTO_TAGGED_POSITIVE", "LEAD_AUTO_TAGGED_INTERESTED"})
        negative_registered = bool(event_types_seen & {"LEAD_AUTO_TAGGED_NEGATIVE", "LEAD_AUTO_TAGGED_NOT_INTERESTED"})
        scoped_502268 = bool(rows) and all(r.get("campaignIds") == [502268] for r in rows)
        redacted_urls = [redact(str(r.get("webhookUrl") or "")) for r in rows]
        record("q10", f"{len(rows)} webhook(s); event types={event_types}; "
                     f"positive auto-tag registered={positive_registered}; "
                     f"negative auto-tag registered={negative_registered}; "
                     f"all scoped to campaignIds=[502268]={scoped_502268}; "
                     f"urls={redacted_urls}")
    except Exception as e:
        record_error("q10", e)

    # q8/q9 — doc-only / guardrail-blocked, never attempted live.
    not_attempted("q8", "customUserFields name/underscore rules need a real lead "
                        "push, which this smoke's guardrail forbids", guardrail=True)
    record("q9", f"HEYREACH_NAME_MAX={HEYREACH_NAME_MAX} is enforced in code before any "
                f"network call; not independently probed against a live 51-character "
                f"name this run", flag="heyreach:doc_only")

    round_trip_ok: bool | None = None
    delete_ok: bool | None = None
    activate_path: str | None = None

    if not smoke_write:
        for qid in ("q4", "q5", "q6", "q7"):
            not_attempted(qid, "--smoke-write was not passed")
        # q1 last — measured across the whole run, read-only phase included.
        _record_rate_limit_answer(provider, record)
        ended = now_iso()
        return _finish(provider, ledger, answers, label, started, ended,
                      round_trip_ok=None, delete_ok=None, seats=seats_raw,
                      campaigns=campaigns_snapshot, activate_path=None)

    created_id: str | None = None
    create_incomplete = False

    def assert_throwaway(cid) -> None:
        if created_id is None or str(cid) != str(created_id):
            raise HeyReachError("smoke guard: refusing to touch a campaign this run did not create")

    try:
        # `LinkedInAccountIds` is REQUIRED by the live API (create_campaign's
        # own docstring) — pass whatever seat id(s) q2 could find, from
        # either source. An empty `known_seat_ids` here means genuinely no
        # seat is knowable by any means this run, which is then a real
        # environment blocker on the read-back below, not a repeat of the
        # code-side bug this fix closes.
        create_config = {"account_ids": known_seat_ids} if known_seat_ids else {}
        created = provider.create_campaign(smoke_name, create_config)
        if not created.id:
            raise HeyReachError("heyreach did not return an id for the smoke campaign")
        created_id = created.id
    except HeyReachCreateIncomplete as e:
        # `create_campaign` raises AFTER the campaign already exists on
        # HeyReach's side — `campaign_id` is "always carried so a caller
        # can clean up" (its own docstring). The old bare `except
        # Exception` above swallowed that id, so a create that's merely
        # INCOMPLETE (e.g. the seat read-back came back empty) used to
        # abandon a live throwaway campaign with none of q4-q7 ever
        # attempted. Carry the id through instead: q4-q6 (building further
        # on a campaign already known incomplete) are skipped below, but
        # q7's delete ladder still runs on it in the `finally`, same as
        # every other path through this function.
        created_id = e.campaign_id
        create_incomplete = True
        for qid in ("q4", "q5", "q6"):
            not_attempted(qid, f"campaign create incomplete, refusing to build on it: {e}")
        writes.flag(smoke_name, "heyreach:create_incomplete", detail=str(e))
    except Exception as e:
        for qid in ("q4", "q5", "q6", "q7"):
            not_attempted(qid, f"campaign create failed: {e}")
        writes.stop(smoke_name, "heyreach:create_failed", detail=str(e))
        _record_rate_limit_answer(provider, record)
        ended = now_iso()
        return _finish(provider, ledger, answers, label, started, ended,
                      round_trip_ok=False, delete_ok=False, seats=seats_raw,
                      campaigns=campaigns_snapshot, activate_path=None)

    try:
        if not create_incomplete:
            # q4/q5: canonical 4-step sequence + the read-back round trip.
            try:
                assert_throwaway(created_id)
                seq = LinkedInSequence(
                    note="",
                    messages=(
                        Step(delay_after_days=3, variants=(Variant(body="message one"),)),
                        Step(delay_after_days=7, variants=(Variant(body="message two"),)),
                        Step(delay_after_days=0, variants=(Variant(body="message three"),)),
                    ),
                    request_delay_after_days=0,
                )
                provider.set_sequence(created_id, seq)
                record("q4", f"body shape won: {provider._sequence_body_shape!r}")
                round_trip_ok = True
                record("q5", "read-back matched exactly what was sent (note, message "
                            "bodies, and delays)")
            except HeyReachSequenceMismatch as e:
                round_trip_ok = False
                record("q4", f"body shape won: {provider._sequence_body_shape!r}")
                record("q5", f"MISMATCH — sent {e.sent!r}, read back {e.read_back!r}",
                      unresolved=True)
                provider._warn(
                    f"SMOKE HARD FAILURE: sequence round trip mismatch — sent "
                    f"{e.sent!r}, read back {e.read_back!r}. This is design risk #1."
                )
            except Exception as e:
                round_trip_ok = False
                record_error("q4", e)
                not_attempted("q5", f"set_sequence failed before a read-back was possible: {e}")

            # q6: probe StartCampaign on the throwaway ONLY. No accounts
            # assigned, no leads pushed.
            try:
                assert_throwaway(created_id)
                try:
                    provider._request("POST", "/campaign/StartCampaign", {"campaignId": int(created_id)})
                    activate_path = "2xx"
                    provider._request("POST", "/campaign/PauseCampaign", {"campaignId": int(created_id)})
                    # This flag is on the WRITES stage (the smoke_name row), not
                    # the questions stage — reasons.py's HEYREACH_SMOKE_FLAGS
                    # scopes 'heyreach:activate_probe_started' to 'writes' only;
                    # flagging it against q6 on 'questions' raises a LedgerError.
                    writes.flag(smoke_name, "heyreach:activate_probe_started",
                               detail="StartCampaign 2xx'd on the throwaway; PauseCampaign "
                                      "issued immediately after")
                    record("q6", "StartCampaign path exists (2xx); paused immediately after "
                                "to stop it")
                except HeyReachError as e:
                    msg = str(e)
                    if "-> 404" in msg or "-> 405" in msg:
                        activate_path = "404/405 (path looks wrong)"
                        record("q6", f"StartCampaign path appears WRONG: {msg}", unresolved=True)
                    else:
                        activate_path = f"error: {msg}"
                        record("q6", f"StartCampaign path exists but errored (not 404/405): {msg}")
            except Exception as e:
                record_error("q6", e)

    finally:
        # q7: delete ladder — HeyReach publishes no documented delete endpoint.
        deleted_via = None
        last_exc: Exception | None = None
        try:
            assert_throwaway(created_id)
            for method, path, needs_body in (
                ("DELETE", "/campaign/DeleteCampaign", False),
                ("POST", "/campaign/DeleteCampaign", True),
                ("POST", "/campaign/Delete", True),
            ):
                try:
                    if needs_body:
                        provider._request(method, path, {"campaignId": int(created_id)})
                    else:
                        provider._request(method, path, params={"campaignId": int(created_id)})
                    deleted_via = f"{method} {path}"
                    break
                except HeyReachError as e:
                    last_exc = e
        except Exception as e:
            last_exc = e

        if deleted_via:
            delete_ok = True
            # Confirmed finding: cleanup succeeding used to `pass_on` this
            # row UNCONDITIONALLY, even when q4/q5's own sequence round
            # trip came back `round_trip_ok is False` — the exact "design
            # risk #1 was proven broken" case then read as a green write
            # stage (`arrived 1, passed 1, stopped []`), with only the
            # `round_trip_ok` extra and the exit code carrying the truth.
            # `heyreach:sequence_failed` is declared in
            # HEYREACH_SMOKE_REASONS['writes'] for exactly this and was
            # never emitted anywhere — stop here instead of passing.
            if round_trip_ok is False:
                writes.stop(smoke_name, "heyreach:sequence_failed",
                           detail="UpdateSequence's read-back did not match what was sent")
            else:
                writes.pass_on(smoke_name)
            record("q7", f"deleted via {deleted_via}")
        else:
            delete_ok = False
            writes.stop(smoke_name, "heyreach:delete_failed", detail=str(last_exc))
            writes.flag(smoke_name, "heyreach:leftover_campaign", detail=str(created_id))
            record("q7", f"no delete path worked; last error: {last_exc}", unresolved=True)
            print(f"MANUAL CLEANUP NEEDED: delete {smoke_name} in the HeyReach UI",
                 file=sys.stderr)

    _record_rate_limit_answer(provider, record)

    ended = now_iso()
    return _finish(provider, ledger, answers, label, started, ended,
                  round_trip_ok=round_trip_ok, delete_ok=delete_ok, seats=seats_raw,
                  campaigns=campaigns_snapshot, activate_path=activate_path)


def _record_rate_limit_answer(provider: HeyReachProvider, record) -> None:
    """q1 — measured across the WHOLE run (every request this instance
    made, read-only and write phases both), never hard-coded, never
    assumed from either contradicting doc table (60/min vs 300/min
    org-wide)."""
    if provider._rate_limit_headers:
        record("q1", f"observed {len(provider._rate_limit_headers)} response(s) carrying "
                     f"a rate-limit/retry-after header this run: "
                     f"{provider._rate_limit_headers[:3]}")
    else:
        record("q1", "no rate-limit headers observed on any response this run — "
                     "do not hard-code either documented table (60/min vs 300/min "
                     "org-wide)", unresolved=True)


def _finish(provider, ledger, answers, label, started, ended, *,
           round_trip_ok, delete_ok, seats, campaigns, activate_path) -> int:
    for i in range(1, 11):
        qid = f"q{i}"
        print(f"{i}. {answers.get(qid, 'UNKNOWN — not attempted')}")
    print(f"evidence: {len(provider._rate_limit_headers)} of this run's responses carried "
         f"a rate-limit/retry-after header; sequence body shape="
         f"{provider._sequence_body_shape!r}; round_trip_ok={round_trip_ok}; "
         f"delete_ok={delete_ok}")

    balanced = ledger.balanced()
    path, report = write_report(
        tool="ingest", label=label or "heyreach-smoke", ledger=ledger,
        started=started, ended=ended,
        extra={"provider": "heyreach", "answers": answers, "seats": seats,
              "campaigns": campaigns, "rate_limit_headers": provider._rate_limit_headers,
              "sequence_body_shape": provider._sequence_body_shape,
              "activate_path": activate_path, "round_trip_ok": round_trip_ok,
              "delete_ok": delete_ok},
    )
    if path:
        print(f"report written: {path}")
    else:
        print(f"report write FAILED: {report.get('run_report_error')}", file=sys.stderr)

    if not balanced:
        return 1
    if round_trip_ok is False:
        return 1
    if delete_ok is False:
        return 1
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--smoke" not in argv:
        print("usage: python3 -m tools.ingest.heyreach --smoke [--smoke-write] [--label LABEL]",
              file=sys.stderr)
        return 0
    label = None
    if "--label" in argv:
        i = argv.index("--label")
        if i + 1 < len(argv):
            label = argv[i + 1]
    smoke_write = "--smoke-write" in argv
    return _run_smoke(label, smoke_write)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
