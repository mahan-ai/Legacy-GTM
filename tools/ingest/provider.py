"""
The interface between `tools/ingest` and whatever platform actually sends
the mail (WP10, `context/process/10-smartlead-migration.md`).

The one rule that makes this work: **the provider adapts to our vocabulary,
never the other way round.** Every hard-won invariant in `preflight.py` —
`delays_ok`, `has_bcc`, `judge_campaign` — is written in OUR terms, and each
provider is responsible for presenting itself in those terms inside its own
module. `Campaign.status` is our own normalised vocabulary (never a vendor's
status ints or strings) and `Step.delay_after_days` is ALWAYS the number of
days to wait AFTER a step, last step 0 — because `preflight.delays_ok` must
never learn which vendor is behind it, and Instantly's inverted "before"
semantics is the exact bug that burned two live batches (tools/ingest/
CLAUDE.md).

Nothing in this module touches the network. It only defines the shape every
provider must present and the factory that picks one.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable, Protocol


class ProviderError(RuntimeError):
    """Raised by the factory on a provider name it does not know."""


# The eight events this system understands, moved here from `events.py`
# (which re-exports this tuple unchanged — see events.INSTANTLY_EVENTS).
# Copied verbatim, same order, from today's events.INSTANTLY_EVENTS: adding
# a ninth name here without also updating every provider's normaliser would
# silently make that event unreachable.
SEND_EVENTS: tuple[str, ...] = (
    "email_sent", "email_bounced", "reply_received", "lead_unsubscribed",
    "lead_interested", "lead_not_interested", "lead_meeting_booked",
    "campaign_completed",
)

# Our own status vocabulary — the only words any judge in this repo may ever
# see, whatever the underlying vendor calls its own statuses.
STATUSES: tuple[str, ...] = (
    "draft", "active", "paused", "completed", "stopped", "unhealthy", "unknown",
)


# ─────────────────────────────────────────────────────────────── dataclasses

# Sequence fields are TUPLES, not lists — a frozen dataclass holding a list
# is a lie (the list is still mutable). Every dataclass below carries `raw`
# last, the untouched source dict, so a caller that needs a vendor-specific
# fact this shape doesn't carry can still reach it without a provider-
# specific import.

@dataclass(frozen=True)
class Variant:
    subject: str = ""
    body: str = ""
    disabled: bool = False


@dataclass(frozen=True)
class Step:
    # ALWAYS our after-semantics: days to wait AFTER this step, last step 0.
    # A provider whose vendor counts delays the other way (Smartlead does)
    # converts on both read and write, inside its own module, so this field
    # never carries the vendor's meaning.
    delay_after_days: int = 0
    variants: tuple[Variant, ...] = ()


@dataclass(frozen=True)
class Schedule:
    timezone: str | None = None
    days: tuple[int, ...] = ()
    start: str | None = None
    end: str | None = None
    raw: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Account:
    email: str
    from_name: str | None = None
    healthy: bool = False
    daily_limit: int = 0
    warmed: bool = False
    bcc: tuple[str, ...] = ()
    raw: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Campaign:
    id: str
    name: str | None = None
    status: str = "unknown"          # one of STATUSES, never a vendor word
    steps: tuple[Step, ...] = ()
    senders: tuple[str, ...] = ()    # lowercased emails
    bcc: tuple[str, ...] = ()        # however the provider expresses it
    text_only: bool = False
    unsubscribe_header: bool = False
    link_tracking: bool = False
    open_tracking: bool = False
    schedule: Schedule | None = None
    raw: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Event:
    name: str                        # one of SEND_EVENTS
    email: str | None = None
    campaign_id: str | None = None
    event_id: str | None = None
    interest: str | None = None
    raw: dict = field(default_factory=dict)


# A documented type alias, not yet a real shape — WP12 (campaign creation)
# gives this structure. Left as `dict` here so `create_campaign`'s signature
# is stable across that later package.
CampaignConfig = dict


# ─────────────────────────────────────────────────────────────────── protocol

class SendingProvider(Protocol):
    """Everything `tools/ingest` needs from a sending platform. Every method
    signature here is load-bearing: U2 (dispatch), U3 (preflight/events) and
    U4 (setup/reconcile/cleanup/lambda) code against these verbatim."""

    name: str
    api_key: str | None
    dry_run: bool
    pushes_skipped: int
    reactivations: int

    # campaigns
    def campaign(self, cid: str) -> Campaign | None: ...
    def campaigns(self) -> list[Campaign]: ...
    def create_campaign(self, name: str, config: CampaignConfig) -> Campaign: ...
    def rename_campaign(self, cid: str, name: str) -> dict: ...
    def update_campaign(self, cid: str, patch: dict) -> dict: ...   # never a 'status' key
    def activate(self, cid: str) -> None: ...                       # the ONLY status write in the repo

    # sequences
    def set_sequence(self, cid: str, steps: list[Step]) -> None: ...

    # accounts
    def accounts(self) -> dict[str, Account]: ...                   # keyed by lowercased email
    def assign_accounts(self, cid: str, emails: list[str]) -> None: ...

    # leads
    def add_lead(self, cid: str, lead: dict) -> bool: ...
    def campaigns_holding(self, emails: list[str]) -> dict[str, set[str]]: ...
    def pause_lead(self, cid: str, email: str) -> bool: ...
    def unsubscribe_lead(self, email: str) -> bool: ...

    # analytics
    def analytics(self) -> list[dict]: ...
    def lead_cap(self, incoming: int) -> dict | None: ...           # None = no cap on this plan

    # webhooks
    def verify_webhook(self, headers: dict, raw_body: bytes) -> bool: ...
    def normalise_event(self, payload: dict, headers: dict | None = None) -> Event | None: ...


# ───────────────────────────────────────────────────────────────────── factory

def _instantly(dry_run: bool, **kwargs) -> "SendingProvider":
    # Lazy import, not at module level, because `instantly.py` imports THIS
    # module (for `Account`/`Campaign`/`Event`/`Step`/`SEND_EVENTS`/
    # `STATUSES`) — importing it back at module load time would be a cycle.
    from .instantly import InstantlyProvider
    return InstantlyProvider(dry_run=dry_run, **kwargs)


def _smartlead(dry_run: bool, **kwargs) -> "SendingProvider":
    # Lazy import for the same reason `_instantly` is: smartlead.py imports
    # THIS module for Account/Campaign/Event/Step/SEND_EVENTS.
    from .smartlead import SmartleadProvider
    return SmartleadProvider(dry_run=dry_run, **kwargs)


def _heyreach(dry_run: bool, **kwargs) -> "SendingProvider":
    # Lazy import for the same reason `_instantly` and `_smartlead` are:
    # heyreach.py imports THIS module for Account/Campaign/Event/Step/Variant.
    from .heyreach import HeyReachProvider
    return HeyReachProvider(dry_run=dry_run, **kwargs)


def _unipile(dry_run: bool, **kwargs) -> "SendingProvider":
    # Lazy import for the same reason `_instantly`/`_smartlead`/`_heyreach`
    # are: unipile_provider.py imports THIS module for Account/Campaign/
    # Event/Step/Schedule/CampaignConfig/ProviderError. WPU9: LinkedIn's
    # own sequencer on Unipile, chosen per campaign row from the Campaigns
    # tab's column L (channel), never by `SENDING_PROVIDER` — see the
    # registry comment below.
    from .unipile_provider import UnipileProvider
    return UnipileProvider(dry_run=dry_run, **kwargs)


# name -> constructor. A `{name: constructor}` registry, not a validated-
# then-ignored name: PROVIDERS (the set of valid names) and the class each
# one builds are the SAME mapping, so registering a provider and wiring its
# constructor are one edit, not two that can drift apart — validating
# `chosen` against a name list and then unconditionally building
# `InstantlyProvider` regardless of which name passed is exactly the bug
# this registry closes. "instantly", "smartlead" and "heyreach" all build
# today.
#
# NOTE: `SENDING_PROVIDER` stays `smartlead`. HeyReach is never selected by
# this env var — LinkedIn is selected PER CAMPAIGN ROW by the Campaigns
# tab's column L `channel` (WPL2's dispatch work), not an env flip.
_REGISTRY: dict[str, Callable[..., SendingProvider]] = {
    "instantly": _instantly,
    "smartlead": _smartlead,
    "heyreach": _heyreach,
    "unipile": _unipile,
}

PROVIDERS = tuple(_REGISTRY)


def resolved_name(name: str | None = None) -> str:
    """The provider name `get()` would pick, without building anything:
    `name`, else `SENDING_PROVIDER`, else `instantly`. Exists so a caller
    that needs to ask the same question `get()` answers — without a second,
    driftable copy of the fallback chain — can do so before deciding how to
    build the client. `dispatch.main()` and `preflight.main()` both do: the
    default ("instantly") case still constructs through their OWN
    module-level `Instantly` name, because that is the exact seam every
    existing `_swap(dispatch, Instantly=...)`/`_swap(preflight,
    Instantly=...)` test double patches, while any other resolved name
    (including "smartlead", registered in `_REGISTRY` above) goes through
    `get()` — so `SENDING_PROVIDER` is never silently ignored for a real
    switch, and today's tests never need to fake the module they don't
    import."""
    return (name or os.environ.get("SENDING_PROVIDER") or "instantly").strip().lower()


def get(dry_run: bool = True, *, name: str | None = None, **kwargs) -> "SendingProvider":
    """Pick a provider by name, falling back to `SENDING_PROVIDER` in the
    environment, falling back to `instantly` when neither is set. An unknown
    name always raises: silently defaulting to Instantly on a typo'd
    `SENDING_PROVIDER` would be exactly the kind of leak
    `context/process/e2e-tests.md` exists to catch.
    """
    chosen = resolved_name(name)
    try:
        constructor = _REGISTRY[chosen]
    except KeyError:
        raise ProviderError(
            f"unknown SENDING_PROVIDER {chosen!r}; known providers: "
            + ", ".join(PROVIDERS)
        ) from None
    return constructor(dry_run, **kwargs)
