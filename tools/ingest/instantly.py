"""
`InstantlyProvider` — today's Instantly client, behind the `SendingProvider`
interface (`tools/ingest/provider.py`).

**Zero behaviour change is the acceptance bar for this file.** The RAW LAYER
below (`campaign_raw`, `campaigns_raw`, `accounts_raw`, `leads_by_email`,
`add_lead`, `campaign_analytics`, `update_campaign`, `rename_campaign`,
`_request`, `_patch_and_recover`, `_warn`) is `class Instantly` moved out of
`dispatch.py` verbatim and renamed — the exact bytes, the exact bugs, the
exact comments, on purpose. It is the thing WP10 proves nothing changed
about. The NORMALISED LAYER underneath it (`campaign`, `campaigns`,
`accounts`, `campaigns_holding`, `analytics`, plus `create_campaign`,
`set_sequence`, `assign_accounts`, `activate`, `pause_lead`,
`unsubscribe_lead`, `lead_cap`, `verify_webhook`, `normalise_event`) is new:
thin adapters that turn the raw dicts this client already fetches into our
own `Campaign`/`Account`/`Event` dataclasses, so `preflight.judge_campaign`
and friends can judge OUR vocabulary and never learn which vendor is behind
it (`context/process/10-smartlead-migration.md` §1).

`Instantly = InstantlyProvider` at the bottom is a deprecated alias, kept
for one wave so every existing `from .dispatch import Instantly` and every
`isinstance`/patch site in `test_ingest.py` keeps working untouched.
"""
from __future__ import annotations

import collections
import copy
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

from .provider import Account, Campaign, Event, STATUSES, Schedule, Step, Variant, SEND_EVENTS


# ═══════════════════════════════════════════════════════════════ the client

class InstantlyProvider:
    """The few Instantly calls dispatch needs. Same dry-run posture as Attio:
    no key or dry run and every push is counted, not sent."""

    name = "instantly"

    def __init__(self, api_key: str | None = None, dry_run: bool = True,
                logger=None) -> None:
        # `is not None`, not `or`: a caller passing an explicit empty
        # string means "no key, don't fall back to the environment" — the
        # only way to force a keyless provider when INSTANTLY_API_KEY is
        # set in the shell (as it always is once `.env` is sourced)
        # without deleting that variable out from under the whole process.
        # Only `None` (the default — argument not passed at all) reads the
        # environment. No existing caller in this repo ever passes `""`
        # today, so this changes nothing for any of them.
        self.api_key = api_key if api_key is not None else os.environ.get("INSTANTLY_API_KEY")
        self.dry_run = dry_run
        self.pushes_skipped = 0
        # How many times `update_campaign`/`rename_campaign` had to repair
        # Instantly's own pause-on-any-PATCH behaviour by re-activating a
        # campaign that was Active before the PATCH (`_patch_and_recover`).
        # A run report reads this off the client instance when it's done —
        # the counter the first step of outreach-platforms-2026-09-16.md
        # asked for, so whether this is actually costing anything is a
        # number, not a feeling.
        self.reactivations = 0
        # Optional callable(message) for the re-activation warning; a bare
        # `print` to stderr when none is given, so a caller with real
        # logging can wire it up without this module knowing what logging
        # framework that is.
        self.logger = logger

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(
            f"https://api.instantly.ai/api/v2{path}",
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {self.api_key}",
                     "Content-Type": "application/json",
                     # Cloudflare in front of api.instantly.ai bans the default
                     # `Python-urllib/3.x` UA outright (error 1010). Any real
                     # product string passes; absence of this header fails.
                     "User-Agent": "gtm-hub-dispatch/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            raise RuntimeError(
                f"instantly {method} {path} -> {e.code}: {e.read()[:300].decode()}"
            ) from None

    # ───────────────────────────────────────────────────────────── raw layer
    # Byte-identical bodies to the old `Instantly`, renamed so the normalised
    # names below are free. `_patch_and_recover`'s int comparison `== 1` and
    # its return of the raw dict are UNCHANGED.

    def campaign_raw(self, campaign_id: str) -> dict | None:
        """The full campaign object, or None if the id doesn't exist. This is
        only the fetch: `preflight.judge_campaign` decides whether the campaign
        is fit to receive (status, delays, BCC, senders, copy). Which campaigns
        *should* receive is still the agent's call, made from Notion."""
        try:
            return self._request("GET", f"/campaigns/{campaign_id}")
        except RuntimeError as e:
            if "-> 404" in str(e):
                return None
            raise

    def accounts_raw(self) -> dict[str, dict]:
        """Every sender account, keyed by lowercased email. Pre-flight checks
        that each sender has a first and last name set, because without them
        the recipient sees the raw address. Reads run in dry run too."""
        if not self.api_key:
            return {}
        out: dict[str, dict] = {}
        cursor, seen = None, set()
        while True:
            path = "/accounts?limit=100"
            if cursor:
                # The cursor carries '&' and '@'; quote it or the query splits.
                path += "&starting_after=" + urllib.parse.quote(cursor, safe="")
            page = self._request("GET", path)
            items = page.get("items") or []
            for acct in items:
                email = (acct.get("email") or "").strip().lower()
                if email:
                    out[email] = acct
            cursor = page.get("next_starting_after")
            if not cursor or not items or cursor in seen:
                return out
            seen.add(cursor)

    def leads_by_email(self, emails: list[str]) -> dict[str, set[str]]:
        """{email: {campaign ids}} for every given email Instantly already
        holds in a campaign. This is the cross-lane exclusion: one question
        to the system that actually sends, no date logic on our side."""
        if not self.api_key:
            return {}
        out: dict[str, set[str]] = collections.defaultdict(set)
        unique = list(dict.fromkeys(e.strip().lower() for e in emails if e and e.strip()))
        for i in range(0, len(unique), 100):
            body = {"contacts": unique[i:i + 100], "in_campaign": True, "limit": 100}
            seen = set()
            while True:
                page = self._request("POST", "/leads/list", body)
                items = page.get("items") or []
                for row in items:
                    # One row per membership; list-only rows have no campaign.
                    if row.get("campaign") and row.get("email"):
                        out[row["email"].strip().lower()].add(row["campaign"])
                # Instantly returns `next_starting_after` on every non-empty
                # page, full or not, so the cursor alone would cost a second,
                # empty request per chunk. A short page is the last page.
                if len(items) < body["limit"] or not page.get("next_starting_after"):
                    break
                cursor = items[-1].get("id")
                if not cursor or cursor in seen:
                    break
                seen.add(cursor)
                body = {**body, "starting_after": cursor}
        return dict(out)

    def add_lead(self, campaign_id: str, lead: dict) -> bool:
        if self.dry_run or not self.api_key:
            self.pushes_skipped += 1
            return True
        self._request("POST", "/leads", {"campaign": campaign_id, **lead})
        return True

    def campaigns_raw(self) -> list[dict]:
        """Every campaign in the workspace, full objects. Paginated exactly
        like `accounts()` — same cursor, same quoting, same stop condition —
        because `instantly_setup` cross-checks its hardcoded PM_CAMPAIGNS
        dict against this list and the two pagers must never drift apart."""
        if not self.api_key:
            return []
        out: list[dict] = []
        cursor, seen = None, set()
        while True:
            path = "/campaigns?limit=100"
            if cursor:
                # Same cursor hazard as accounts(): it carries '&' and '@'.
                path += "&starting_after=" + urllib.parse.quote(cursor, safe="")
            page = self._request("GET", path)
            items = page.get("items") or []
            out.extend(items)
            cursor = page.get("next_starting_after")
            if not cursor or not items or cursor in seen:
                return out
            seen.add(cursor)

    def campaign_analytics(self) -> list[dict]:
        """Per-campaign lead and contact counts. VERIFIED: a bare JSON list
        ({campaign_id, campaign_name, leads_count, contacted_count, ...}) —
        unlike every other list endpoint here, this one is not paginated."""
        if not self.api_key:
            return []
        return self._request("GET", "/campaigns/analytics")

    def update_campaign(self, campaign_id: str, patch: dict) -> dict:
        """PATCH the campaign (VERIFIED route: POST and PUT both 404 on
        this endpoint). The never-activate-a-campaign-that-wasn't-already-
        Active invariant lives here, in the client, first line, non-
        negotiable — so no caller, present or future, can PATCH a status
        through this method.

        Instantly pauses ANY active campaign on ANY PATCH — a bare rename
        included (tools/ingest/CLAUDE.md, seen twice on 2026-09-14/15) —
        so this method absorbs that side effect itself rather than leaving
        every caller to remember to check and fix it: see
        `_patch_and_recover`, which reads the campaign's status before the
        PATCH and re-activates only if it was Active and came back
        something else. `reactivated: True` rides in the returned dict
        when that happened; `self.reactivations` counts it across the
        client's lifetime so a run report can carry the number.
        """
        if "status" in patch:
            raise ValueError("update_campaign refuses a 'status' key: "
                             "campaigns are never activated or paused from here")
        if self.dry_run or not self.api_key:
            return {"dry_run": True, "id": campaign_id, "patch": patch}
        return self._patch_and_recover(campaign_id, patch)

    def rename_campaign(self, campaign_id: str, name: str) -> dict:
        """The one sanctioned name write in the repo (campaign_reconcile.py's
        renames). `update_campaign` by convention never carries a `name` key
        — renaming is not configuring — so this is the dedicated route for
        it, through the SAME pause-recovery path (`_patch_and_recover`) as
        `update_campaign`. Nothing outside this class needs `_request` for a
        rename any more.
        """
        if self.dry_run or not self.api_key:
            return {"dry_run": True, "id": campaign_id, "patch": {"name": name}}
        return self._patch_and_recover(campaign_id, {"name": name})

    def _patch_and_recover(self, campaign_id: str, patch: dict) -> dict:
        """PATCH `campaign_id`, then repair Instantly's own pause-on-any-
        PATCH behaviour: read the campaign's status BEFORE the PATCH, and
        if it was Active (1) and comes back anything else afterward, POST
        `/campaigns/{id}/activate` and read back once more. A campaign
        that was NOT Active before this PATCH is never activated here,
        whatever status it lands on — this is recovery from a side effect
        Instantly itself causes, never a way to turn on a Draft or Paused
        campaign.

        Only reached from a live client: `update_campaign` and
        `rename_campaign` both return before this point for a dry run or a
        missing key, so a dry-run client never PATCHes and therefore never
        needs to recover from one either.
        """
        before = self.campaign_raw(campaign_id) or {}
        was_active = before.get("status") == 1
        self._request("PATCH", f"/campaigns/{campaign_id}", patch)
        after = self.campaign_raw(campaign_id) or {}
        result = dict(after)
        if was_active and after.get("status") != 1:
            self._warn(f"instantly campaign {campaign_id} was paused by its "
                      f"own PATCH; re-activating")
            self._request("POST", f"/campaigns/{campaign_id}/activate", {})
            after = self.campaign_raw(campaign_id) or {}
            result = dict(after)
            result["reactivated"] = True
            self.reactivations += 1
        return result

    def _warn(self, message: str) -> None:
        if callable(self.logger):
            self.logger(message)
        else:
            print(f"[instantly] {message}", file=sys.stderr)

    # ─────────────────────────────────────────────────────── normalised layer
    # Thin: every one of these reuses a raw fetch above and hands the result
    # through the module-level adapters at the bottom of this file. Nothing
    # here talks to the network directly.

    def campaign(self, cid: str) -> Campaign | None:
        return to_campaign(self.campaign_raw(cid))

    def campaigns(self) -> list[Campaign]:
        return [to_campaign(c) for c in self.campaigns_raw()]

    def accounts(self) -> dict[str, Account]:
        return {email: to_account(raw) for email, raw in self.accounts_raw().items()}

    # Same object, not a copy — the cross-lane exclusion question is
    # identical under either name.
    campaigns_holding = leads_by_email
    # Per-campaign lead and contact counts, same object as the raw fetch:
    # `analytics()` is already provider-shaped (a bare list of dicts), so
    # there is nothing to adapt.
    analytics = campaign_analytics

    def create_campaign(self, name: str, config: dict) -> Campaign:
        """Dry run or no key: a placeholder Campaign, never a network call.
        Live: `POST /campaigns` with the name plus whatever config the
        caller supplies (the endpoint is already proven by
        `campaign_reconcile.py`'s live creates)."""
        if self.dry_run or not self.api_key:
            return Campaign(id="", name=name, raw={"dry_run": True})
        raw = self._request("POST", "/campaigns", {"name": name, **config})
        return to_campaign(raw)

    def set_sequence(self, cid: str, steps: list[Step]) -> None:
        """Read-modify-write of the WHOLE `sequences` object, same discipline
        as `instantly_setup._replace_delays`/`build_patch` (tools/ingest/
        CLAUDE.md's gotcha: "Changing a step delay means sending the WHOLE
        sequences object back, so deep-copy it and mutate only the delay
        int — anything you drop from a variant is copy you have silently
        deleted."). `Step`/`Variant` only carry the fields OUR judges care
        about (`delay_after_days`, `subject`, `body`, `disabled`) — a live
        step or variant can carry more (`delay_unit`, `type`, a variant's
        own `id`, anything Instantly adds later), so this deep-copies the
        CURRENTLY LIVE sequence and mutates only the fields `Step`/`Variant`
        know about, leaving everything else on a matched step/variant
        untouched. `delay` is still sent verbatim as `step.delay_after_days`
        — Instantly already counts delays the way we do (days to wait AFTER
        a step) — there is no conversion here, unlike a provider whose
        vendor counts the other way.

        A step or variant beyond the live sequence's length (the caller is
        growing the sequence) is written bare, with only the fields this
        dataclass knows about. A live step or variant beyond `steps`'s own
        length is dropped — the caller asked for exactly this many.

        The live fetch only happens when there is something to fetch: a
        dry-run or keyless client (the common case today, since nothing yet
        calls this in production) skips the read entirely and builds the
        same bare shape it always has, so this never turns a no-op call
        into a network request."""
        live_sequence: dict = {}
        if not self.dry_run and self.api_key:
            current = self.campaign_raw(cid) or {}
            live_sequence = copy.deepcopy((current.get("sequences") or [{}])[0])
        live_steps: list[dict] = live_sequence.get("steps") or []

        new_steps = []
        for i, step in enumerate(steps):
            base = copy.deepcopy(live_steps[i]) if i < len(live_steps) else {}
            base["delay"] = step.delay_after_days
            live_variants = base.get("variants") or []
            new_variants = []
            for j, v in enumerate(step.variants):
                vbase = copy.deepcopy(live_variants[j]) if j < len(live_variants) else {}
                vbase["subject"] = v.subject
                vbase["body"] = v.body
                if v.disabled:
                    vbase["v_disabled"] = True
                else:
                    vbase.pop("v_disabled", None)
                new_variants.append(vbase)
            base["variants"] = new_variants
            new_steps.append(base)

        live_sequence["steps"] = new_steps
        body = {"sequences": [live_sequence]}
        self.update_campaign(cid, body)

    def assign_accounts(self, cid: str, emails: list[str]) -> None:
        self.update_campaign(cid, {"email_list": list(emails)})

    def activate(self, cid: str) -> None:
        """The only status write in the repo. Nothing in the repo calls this
        in WP10 — activation is a human/agent go step, taken once a Draft
        campaign has leads (Instantly refuses to activate an empty
        campaign, so push-then-activate is the only order)."""
        if self.dry_run or not self.api_key:
            return
        self._request("POST", f"/campaigns/{cid}/activate", {})

    def pause_lead(self, cid: str, email: str) -> bool:
        raise NotImplementedError(
            "no verified Instantly v2 endpoint for pausing one lead "
            "(context/process/10-smartlead-migration.md §7) — never invent a URL"
        )

    def unsubscribe_lead(self, email: str) -> bool:
        raise NotImplementedError(
            "no verified Instantly v2 endpoint for unsubscribing one lead "
            "(context/process/10-smartlead-migration.md §7) — never invent a URL"
        )

    def lead_cap(self, incoming: int) -> dict | None:
        """Mirrors `preflight.fetch_lead_cap`'s arithmetic exactly. Imported
        function-local, not at module level, so there is one definition of
        the 25,000 ceiling and no import cycle (`preflight.py` imports THIS
        module for the account/campaign/event adapters). Nothing in WP10
        calls this method — it exists so a future caller has one place to
        ask "is there room", same shape as `preflight.fetch_lead_cap`."""
        from .preflight import WORKSPACE_LEAD_CAP
        if not self.api_key:
            return None
        used = sum(row.get("leads_count") or 0 for row in self.campaign_analytics())
        return {
            "limit": WORKSPACE_LEAD_CAP,
            "used": used,
            "incoming": incoming,
            "would_exceed": used + incoming > WORKSPACE_LEAD_CAP,
        }

    def verify_webhook(self, headers: dict, raw_body: bytes) -> bool:
        """Instantly signs nothing; the Lambda's `?k=` shared secret is the
        only gate today. WP11's Smartlead HMAC is the real implementation."""
        return True

    def normalise_event(self, payload: dict, headers: dict | None = None) -> Event | None:
        return to_event(payload, headers)


# ═══════════════════════════════════════════════════════ module-level adapters
# Called both from the methods above and, directly, by preflight.py's
# compatibility shim — kept as plain functions rather than methods so a
# caller with just a raw dict (no client instance) can still normalise it.

# Instantly campaign `status` ints -> our own vocabulary. Keys are EXACTLY
# `preflight.STATUS_NAME`'s keys (0, 1, 2, 3, 4, -99, -1, -2) — test_provider
# proves this, so a status Instantly introduces later and preflight already
# knows about can never silently fall through here as "unknown" while
# preflight calls it something else.
STATUS_WORD: dict[int, str] = {
    0: "draft", 1: "active", 2: "paused", 3: "completed", 4: "unknown",
    -99: "unhealthy", -1: "unhealthy", -2: "unhealthy",
}


def status_word(raw) -> str:
    """`raw` is expected to be an int (bools excluded — `True`/`False` are
    `int` subclasses in Python and neither is a real Instantly status).
    None, a string, or an int Instantly hasn't documented all read the same
    way: "unknown" — today's `status=None` campaign fails pre-flight and
    must keep failing, not silently pass as some default status word."""
    if isinstance(raw, bool) or not isinstance(raw, int):
        return "unknown"
    return STATUS_WORD.get(raw, "unknown")


def to_schedule(raw: dict | None) -> Schedule | None:
    if not raw:
        return None
    s = (raw.get("schedules") or [{}])[0]
    timing = s.get("timing") or {}
    days = tuple(sorted(int(k) for k, v in (s.get("days") or {}).items() if v))
    return Schedule(timezone=s.get("timezone"), days=days,
                    start=timing.get("from"), end=timing.get("to"), raw=raw)


def to_campaign(raw: dict | None) -> Campaign | None:
    if raw is None:
        return None
    steps_raw = (raw.get("sequences") or [{}])[0].get("steps") or []
    steps = tuple(
        Step(
            delay_after_days=int(s.get("delay") or 0),
            # Disabled variants are KEPT, in order: preflight numbers
            # variants 1-based including disabled ones
            # (`preflight.copy_texts`), so dropping one here would shift
            # every variant number after it out from under that code.
            variants=tuple(
                Variant(subject=v.get("subject") or "", body=v.get("body") or "",
                       disabled=bool(v.get("v_disabled")))
                for v in (s.get("variants") or [])
            ),
        )
        for s in steps_raw
    )
    senders = tuple(str(e).strip().lower() for e in (raw.get("email_list") or []) if e)
    # VERBATIM, never lowercased or stripped: `preflight`'s BCC check is an
    # exact membership test (`REQUIRED_BCC in campaign['bcc_list']`) and
    # normalising here would silently pass a campaign that fails today. The
    # legacy `bcc` key (always null) is ignored on purpose.
    bcc = tuple(b for b in (raw.get("bcc_list") or []) if b)
    return Campaign(
        id=str(raw.get("id") or ""),
        name=raw.get("name"),
        status=status_word(raw.get("status")),
        steps=steps,
        senders=senders,
        bcc=bcc,
        text_only=bool(raw.get("text_only")),
        unsubscribe_header=bool(raw.get("insert_unsubscribe_header")),
        link_tracking=bool(raw.get("link_tracking")),
        open_tracking=bool(raw.get("open_tracking")),
        schedule=to_schedule(raw.get("campaign_schedule")),
        raw=raw,
    )


def to_account(raw: dict) -> Account:
    email = (raw.get("email") or "").strip().lower()
    first, last = raw.get("first_name"), raw.get("last_name")
    # BOTH required: this is what keeps preflight's "sender X has no
    # first_name or last_name set in Instantly" failure firing on exactly
    # the same accounts as today.
    from_name = f"{first} {last}" if (first and last) else None
    return Account(
        email=email,
        from_name=from_name,
        healthy=raw.get("status") in (1, 3),   # preflight.HEALTHY_ACCOUNT_STATUS
        daily_limit=int(raw.get("daily_limit") or 0),
        warmed=raw.get("warmup_status") == 1,
        bcc=(),   # Instantly has no per-account BCC; that field is Smartlead's
        raw=raw,
    )


def to_event(payload: dict, headers: dict | None = None) -> Event | None:
    """The body of `InstantlyProvider.normalise_event`. `events.py` is NOT
    rewired to call this in WP10 (that wiring is WP14's) — it exists here,
    proved by fixtures only, so the later package has a normaliser waiting
    for it rather than a blank page."""
    from .events import _dig
    name = str(_dig(payload, "event_type", "event", "type", default="")).strip().lower()
    if name not in SEND_EVENTS:
        return None
    email = _dig(payload, "lead_email", "lead.email", "email", "lead.email_address")
    cid = _dig(payload, "campaign_id", "campaign.id", "campaignId")
    event_id = _dig(payload, "id", "event_id", "uuid") or None
    interest = _dig(payload, "interest_status", "lead_interest_status", "interest") or None
    return Event(
        name=name,
        email=email,
        campaign_id=str(cid) if cid else None,
        event_id=event_id,
        interest=interest,
        raw=payload,
    )


# Deprecated alias, one wave: every existing `Instantly(...)` construction
# and `isinstance(x, Instantly)` check keeps working untouched.
Instantly = InstantlyProvider
