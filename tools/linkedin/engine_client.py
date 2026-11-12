"""
The Python HTTP client for the ten facade routes WPU9 puts behind
`x-engine-key` (`context/process/12-linkedin-engine-prd.md` §3.2, the
method-to-endpoint contract; §3.2's three `orderKey` rules). `urllib`
only — Python 3.14 standard library, no SDK, no `pip install convex`, no
Convex deploy key. A deploy key is a full-access admin credential; the
facade exists precisely to keep it off this runtime (PRD §3.2 "Why a
secret header and not the Python Convex client").

**The one distinction every route answer makes**: a DEFINITE outcome (a
status in `DEFINITE_STATUSES`) versus an UNKNOWN one (every other status,
and every transport error — a timeout, a dropped connection, a 5xx). A
definite rejection may roll an enrollment back to `Never sent`. An unknown
outcome may NEVER be treated as a rejection: the HTTP response can be lost
after Convex has already committed the enrollment, and rolling back would
then leave a live engine order represented as never enrolled — releasing
cross-channel exclusion it should still be holding (review F8). `submit_order`
is the resolver that keeps that promise across retries, on one deterministic
`orderKey` with no stored state between attempts.

A 404 from `GET /orders/{orderKey}` is `not_present_yet`, never proof of
rejection (round two F5): the original `POST /orders` this client is
retrying can still be executing while the lookup runs, so an absent read
does not stop that write from committing a moment later. The only way to
abandon an uncertain submission is `cancel_order`, which writes a
cancellation tombstone the engine's create mutation checks atomically —
this module never turns a lost response into a local rollback.

Every test in `test_engine_client.py` runs against a `FakeOpener`; there is
no network path anywhere in this module's test suite.
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from typing import Callable

# ─────────────────────────────────────────────────────────────── constants

ENGINE_URL_ENV = "ENGINE_URL"
ENGINE_KEY_ENV = "ENGINE_FACADE_KEY"
ENGINE_KEY_HEADER = "x-engine-key"
TIMEOUT_SECONDS = 20

# Every other status code, and every transport error (timeout, dropped
# connection, DNS failure), is UNKNOWN — never a rejection. This set is the
# single source of truth for that split; nothing below hardcodes a status
# number outside it without checking membership here first.
DEFINITE_STATUSES: frozenset[int] = frozenset({200, 201, 400, 401, 403, 409, 422})

# The closed set of `error` codes a 422 on `POST /orders` may carry and
# still count as a DEFINITE rejection. An unrecognised code is not a
# licence to roll back — it is treated as UNKNOWN instead (PRD §3.2).
ORDER_REFUSAL_CODES: frozenset[str] = frozenset({
    "sequence:order_cancelled",
    "sequence:duplicate_profile",
    "order:key_conflict",
    "order:malformed",
    "engine:unauthorized",
    # 2026-10-08: a `note` campaign on a seat with no LinkedIn Premium
    # (orders.ts `create`, the note gate). Nothing was enrolled; the same
    # order may be sent again once the seat shows Premium.
    "sequence:note_needs_premium",
})

# The closed set of codes `cancel_order` may carry — checked BEFORE any
# request is issued (PRD §5.6, §3.2 cancel route).
CANCEL_CODES: tuple[str, ...] = (
    "sequence:replied",
    "sequence:unsubscribed",
    "sequence:do_not_contact",
    "sequence:channel_window_open",
    "sequence:abandoned_uncertain",
    "sequence:order_cancelled",
)

# The closed set of reasons a suppression verdict's `reasons` list may cite
# (PRD §3.2 suppression push, round two F1/F2).
SUPPRESSION_REASONS: tuple[str, ...] = (
    "do_not_contact",
    "unsubscribed",
    "cross_channel_reply",
    "email_window_open",
)

HOLDING_CHUNK = 100


# ─────────────────────────────────────────────────────────────── exceptions

class EngineError(RuntimeError):
    """Base for everything this module raises."""


class EngineUnknown(EngineError):
    """The submission's outcome is UNKNOWN: a timeout, a 5xx, a dropped
    connection, an unparsable body, or a 422 carrying a code outside
    `ORDER_REFUSAL_CODES`. The caller HOLDS the row — never a rollback,
    never treated as a rejection (review F8)."""

    def __init__(self, message: str, *, order_key: str | None = None,
                 status: int | None = None, attempts: int = 0) -> None:
        super().__init__(message)
        self.order_key = order_key
        self.status = status
        self.attempts = attempts


class EngineRejected(EngineError):
    """A DEFINITE rejection: a 4xx carrying a code from a closed list. The
    caller may roll the enrollment back to `Never sent`."""

    def __init__(self, message: str, *, code: str, status: int,
                 order_key: str | None = None, detail: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.order_key = order_key
        self.detail = detail


class EngineConflict(EngineRejected):
    """409, code `order:key_conflict` — an `orderKey` reused with different
    immutable content."""


class EngineAuthError(EngineRejected):
    """401/403, code `engine:unauthorized` — the facade key was refused."""


# ─────────────────────────────────────────────────────────────── pure helpers

def normalize_outbound_text(text: str) -> str:
    """`\\r\\n` -> `\\n`, then `\\r` -> `\\n`, then `.strip()`. Byte-for-byte
    identical to `tools/ingest/render_linkedin.normalize_outbound_text` and
    to `convex/sequence.ts`'s `normalizeOutboundText`. Re-implemented here,
    NOT imported, so this module carries no `tools.ingest` dependency."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text.strip()


def _utf16_units(ch: str) -> tuple[int, ...]:
    """The one or two UTF-16 code units a single Python code point encodes
    to. A BMP character (`ord(ch) <= 0xFFFF`) is one unit, identical to
    JavaScript's `charCodeAt`. A non-BMP character (an emoji, say) is a
    surrogate pair — computed by hand here rather than round-tripped
    through `str.encode('utf-16-le')`, so the loop in `body_hash` stays a
    plain integer loop with no byte-order bookkeeping."""
    cp = ord(ch)
    if cp <= 0xFFFF:
        return (cp,)
    cp -= 0x10000
    high_surrogate = 0xD800 + (cp >> 10)
    low_surrogate = 0xDC00 + (cp & 0x3FF)
    return (high_surrogate, low_surrogate)


def body_hash(text: str) -> str:
    """FNV-1a, 32-bit — NOT sha256. Mirrors `convex/sequence.ts:bodyHash`
    exactly, iterating UTF-16 code units of the normalised text so an
    emoji in copy hashes the same on both sides. The engine's verifier
    compares a read-back message against this value byte for byte
    (PRD §5.5, §7.3 rule 7); a sha256 here would silently break every send
    verification."""
    normalized = normalize_outbound_text(text)
    h = 0x811C9DC5
    for ch in normalized:
        for unit in _utf16_units(ch):
            h ^= unit
            h = (h * 0x01000193) & 0xFFFFFFFF
    return format(h, "08x")


def order_material(campaign_id: str, person_id: str, seat_id: str,
                    body_hashes: Sequence[str]) -> str:
    return "\n".join([campaign_id, person_id, seat_id, *body_hashes])


def order_key(campaign_id: str, person_id: str, seat_id: str,
              body_hashes: Sequence[str]) -> str:
    """Deterministic: the same content always produces the same key, which
    is what makes a retry after an UNKNOWN outcome safe with no stored
    state (PRD §3.2, review F8). The `nairon-order-key` domain prefix is
    what keeps this string different from `order_immutable_hash`'s over
    the identical material — the engine never recomputes either, it stores
    the hash and compares it on a repeat `orderKey`."""
    material = order_material(campaign_id, person_id, seat_id, body_hashes)
    return hashlib.sha256(b"nairon-order-key\n" + material.encode("utf-8")).hexdigest()


def order_immutable_hash(campaign_id: str, person_id: str, seat_id: str,
                          body_hashes: Sequence[str]) -> str:
    """Stored on the enrollment at creation and never patched. A repeat
    `orderKey` whose freshly computed `order_immutable_hash` does not match
    the stored one is a 409 (`EngineConflict`), never a silent overwrite."""
    material = order_material(campaign_id, person_id, seat_id, body_hashes)
    return hashlib.sha256(b"nairon-order-immutable\n" + material.encode("utf-8")).hexdigest()


# ─────────────────────────────────────────────────────────────── the client

# The injection seam: (request, timeout) -> (status, body). Every test in
# test_engine_client.py passes a FakeOpener here; there is no network path
# in the test suite.
Opener = Callable[[urllib.request.Request, int], tuple[int, bytes]]


class EngineClient:
    """`urllib` over the ten facade routes of PRD §3.2. Carries only the
    `x-engine-key` shared secret — never a Convex deploy key, which the
    facade exists precisely to keep off this runtime."""

    def __init__(self, base_url: str | None = None, api_key: str | None = None, *,
                 timeout: int = TIMEOUT_SECONDS, dry_run: bool = True,
                 opener: Opener | None = None, logger=None) -> None:
        self.base_url = (base_url or os.environ.get(ENGINE_URL_ENV) or "").rstrip("/")
        self.api_key = api_key or os.environ.get(ENGINE_KEY_ENV)
        self.timeout = timeout
        self.dry_run = dry_run
        self.writes_skipped = 0
        self.last_status: int | None = None
        self._opener: Opener = opener or self._default_opener
        self._logger = logger

    # ---------------------------------------------------------- transport

    @staticmethod
    def _default_opener(request: urllib.request.Request, timeout: int) -> tuple[int, bytes]:
        """`urlopen`, mapping an HTTP error response to `(code, body)` (it
        is still a definite answer, just a 4xx/5xx one) and every transport
        failure — DNS, TLS, connection refused, a timed-out socket — to a
        raised `EngineUnknown`. Never logs or includes the request's
        `x-engine-key` header in the raised message."""
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.getcode(), response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()
        except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
            raise EngineUnknown(
                f"engine transport error: {exc.__class__.__name__}"
            ) from None

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _headers(self) -> dict[str, str]:
        return {
            "content-type": "application/json",
            "accept": "application/json",
            ENGINE_KEY_HEADER: self.api_key or "",
        }

    def _do_request(self, method: str, path: str, body: dict | None = None) -> tuple[int, bytes]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            self._url(path), data=data, headers=self._headers(), method=method,
        )
        status, raw = self._opener(request, self.timeout)
        self.last_status = status
        if self._logger is not None:
            # Method, path and status only — never a header, never the key.
            self._logger.info(f"engine {method} {path} -> {status}")
        return status, raw

    def _get(self, path: str) -> tuple[int, bytes]:
        return self._do_request("GET", path)

    def _post(self, path: str, body: dict) -> tuple[int, bytes]:
        return self._do_request("POST", path, body)

    def _put(self, path: str, body: dict) -> tuple[int, bytes]:
        return self._do_request("PUT", path, body)

    @staticmethod
    def _parse_json_or_none(raw: bytes) -> dict | list | None:
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None

    @staticmethod
    def _safe_text(raw: bytes) -> str:
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return ""

    def _expect_ok(self, status: int, raw: bytes, context: str,
                    ok_statuses: tuple[int, ...] = (200,)) -> dict:
        """The generic answer for every non-order route: a status in
        `ok_statuses` (and in `DEFINITE_STATUSES`) parses and returns; a
        4xx from the closed list raises the matching definite exception;
        anything else — including a status outside `DEFINITE_STATUSES` and
        an ok status whose body will not parse — is `EngineUnknown`."""
        if status in ok_statuses and status in DEFINITE_STATUSES:
            parsed = self._parse_json_or_none(raw)
            if parsed is None:
                raise EngineUnknown(f"{context}: response body did not parse", status=status)
            return parsed
        if status not in DEFINITE_STATUSES:
            raise EngineUnknown(f"{context}: unexpected status {status}", status=status)
        if status in (401, 403):
            raise EngineAuthError(
                f"{context}: engine rejected the facade key",
                code="engine:unauthorized", status=status,
            )
        if status == 409:
            raise EngineConflict(
                f"{context}: conflict", code="order:key_conflict", status=status,
            )
        if status == 400:
            parsed = self._parse_json_or_none(raw) or {}
            raise EngineRejected(
                f"{context}: rejected", code=parsed.get("error", "order:malformed"),
                status=400, detail=self._safe_text(raw),
            )
        # status == 422 and not one of ok_statuses
        parsed = self._parse_json_or_none(raw) or {}
        code = parsed.get("error")
        if code in ORDER_REFUSAL_CODES:
            raise EngineRejected(
                f"{context}: rejected", code=code, status=422, detail=self._safe_text(raw),
            )
        raise EngineUnknown(f"{context}: unrecognised 422 code {code!r}", status=422)

    # ---------------------------------------------------------- campaigns

    def list_campaigns(self) -> dict:
        status, raw = self._get("/campaigns")
        return self._expect_ok(status, raw, "list_campaigns")

    def get_campaign(self, campaign_id: str) -> dict | None:
        status, raw = self._get(f"/campaigns/{campaign_id}")
        if status == 404:
            return None
        return self._expect_ok(status, raw, "get_campaign")

    def put_campaign(self, campaign_id: str, row: dict) -> dict:
        if self.dry_run:
            self.writes_skipped += 1
            return {"dryRun": True, "campaignId": campaign_id}
        status, raw = self._put(f"/campaigns/{campaign_id}", row)
        return self._expect_ok(status, raw, "put_campaign")

    def activate_campaign(self, campaign_id: str, *, live: bool, by: str, reason: str) -> dict:
        """Idempotent by content. An UNKNOWN outcome never flips the flag
        again — it re-reads `get_campaign` instead (review F9). A second
        blind POST on an uncertain first one could double-flip a flag that
        a slow-but-successful first request already set correctly."""
        if self.dry_run:
            self.writes_skipped += 1
            return {"dryRun": True, "campaignId": campaign_id}
        body = {"live": live, "by": by, "reason": reason}
        try:
            status, raw = self._post(f"/campaigns/{campaign_id}/activate", body)
        except EngineUnknown:
            return self._resolve_activate_by_read(campaign_id)
        if status not in DEFINITE_STATUSES:
            return self._resolve_activate_by_read(campaign_id)
        return self._expect_ok(status, raw, "activate_campaign")

    def _resolve_activate_by_read(self, campaign_id: str) -> dict:
        # get_campaign itself raises EngineUnknown on a non-definite status
        # or a transport failure, which is exactly "if the re-read is
        # itself unknown, raise EngineUnknown" — no separate branch needed.
        campaign = self.get_campaign(campaign_id)
        if campaign is None:
            raise EngineUnknown(
                f"activate_campaign: unresolved, campaign {campaign_id!r} absent on re-read"
            )
        return {"campaign": campaign, "changed": False, "resolvedByRead": True}

    # -------------------------------------------------------------- orders

    def _interpret_order_attempt(self, status: int, raw: bytes) -> tuple[str, dict | None]:
        """One POST /orders attempt's outcome: `('created'|'exists', body)`
        on a parseable 201/200, or `('unknown', None)` for anything this
        attempt cannot resolve. A DEFINITE rejection raises immediately —
        it is never something `submit_order` retries past."""
        if status not in DEFINITE_STATUSES:
            return "unknown", None
        if status in (200, 201):
            parsed = self._parse_json_or_none(raw)
            if parsed is None:
                return "unknown", None
            return ("created" if status == 201 else "exists"), parsed
        if status == 409:
            raise EngineConflict(
                "order rejected: key conflict", code="order:key_conflict", status=409,
                detail=self._safe_text(raw),
            )
        if status in (401, 403):
            raise EngineAuthError(
                "order rejected: facade key unauthorized",
                code="engine:unauthorized", status=status,
            )
        if status == 400:
            parsed = self._parse_json_or_none(raw) or {}
            # POST /orders' 400/422 bodies are the raw CreateResult
            # (orders.ts's `refused()`), which names the field `code` —
            # NOT the generic `{error: ...}` shape every other route in
            # this module reads via `_expect_ok`. Reading `error` here
            # always finds nothing, so `order:malformed`'s fallback fired
            # on every 400 by coincidence, and the 422 branch below always
            # fell through to UNKNOWN (review finding, WPU9: confirmed
            # live — a 422 `{"code": "sequence:duplicate_profile", ...}`
            # was never classified as a definite rejection).
            raise EngineRejected(
                "order rejected", code=parsed.get("code", "order:malformed"),
                status=400, detail=self._safe_text(raw),
            )
        # status == 422 — same CreateResult shape, same `code` field.
        parsed = self._parse_json_or_none(raw) or {}
        code = parsed.get("code")
        if code in ORDER_REFUSAL_CODES:
            raise EngineRejected(
                "order rejected", code=code, status=422, detail=self._safe_text(raw),
            )
        return "unknown", None

    def create_order(self, order: dict) -> dict:
        """One order, one POST, no retry — `submit_order` is the resolver
        that retries on the deterministic `orderKey`; this is the raw
        route for a caller that wants a single attempt's answer."""
        if self.dry_run:
            self.writes_skipped += 1
            return {"dryRun": True, "orderKey": order.get("orderKey")}
        status, raw = self._post("/orders", order)
        outcome, parsed = self._interpret_order_attempt(status, raw)
        if outcome == "unknown":
            raise EngineUnknown(
                "order submission outcome unknown",
                order_key=order.get("orderKey"), status=status, attempts=1,
            )
        return parsed  # type: ignore[return-value]

    def get_order(self, order_key: str) -> dict | None:
        """`None` means NOT PRESENT YET (404) — never proof the order was
        not accepted (round two F5). The original `POST /orders` this
        lookup is resolving can still be executing while it runs."""
        status, raw = self._get(f"/orders/{order_key}")
        if status == 404:
            return None
        return self._expect_ok(status, raw, "get_order")

    def submit_order(self, order: dict, *, attempts: int = 3) -> dict:
        """THE resolver (review F8, round two F5). POSTs the SAME order
        body under the SAME `orderKey` every attempt. A DEFINITE answer
        (201 created, 200 idempotent repeat, or a rejection) returns or
        raises immediately. An UNKNOWN answer — a timeout, a 5xx, a body
        that will not parse — is resolved, before the next attempt, by
        `get_order`: a dict RESOLVES the submission (`resolvedBy:
        'lookup'`); a `None` (404) resolves nothing, because the original
        POST may still be committing, so the loop keeps going. Only after
        `attempts` unresolved POSTs does this raise `EngineUnknown` — the
        caller HOLDS the row, never rolls it back."""
        order_key = order.get("orderKey")
        if self.dry_run:
            self.writes_skipped += 1
            return {
                "dryRun": True,
                "orderKey": order_key,
                "enrollmentId": None,
                "created": True,
                "state": "dryRun",
                "resolvedBy": "post",
            }

        last_status: int | None = None
        for attempt in range(1, attempts + 1):
            try:
                status, raw = self._post("/orders", order)
            except EngineUnknown:
                outcome, parsed, status = "unknown", None, None
            else:
                last_status = status
                outcome, parsed = self._interpret_order_attempt(status, raw)

            if outcome in ("created", "exists"):
                parsed = parsed or {}
                return {
                    "orderKey": parsed.get("orderKey", order_key),
                    "enrollmentId": parsed.get("enrollmentId"),
                    "created": outcome == "created",
                    "state": parsed.get("state"),
                    "resolvedBy": "post",
                }

            if attempt < attempts:
                try:
                    looked_up = self.get_order(order_key)
                except EngineUnknown:
                    looked_up = None  # the lookup itself resolved nothing
                if looked_up is not None:
                    return {
                        "orderKey": looked_up.get("orderKey", order_key),
                        "enrollmentId": looked_up.get("enrollmentId"),
                        "created": False,
                        "state": looked_up.get("state"),
                        "resolvedBy": "lookup",
                    }

        raise EngineUnknown(
            f"order submission unresolved after {attempts} attempts",
            order_key=order_key, status=last_status, attempts=attempts,
        )

    def holding(self, person_ids: list[str]) -> dict[str, set[str]]:
        """`GET /orders/holding`, chunked at `HOLDING_CHUNK` person ids per
        request, results merged. The Protocol's `campaigns_holding` takes
        emails; the email-to-`personId` translation happens in
        `unipile_provider.py`, before this call."""
        merged: dict[str, set[str]] = {}
        for start in range(0, len(person_ids), HOLDING_CHUNK):
            chunk = person_ids[start:start + HOLDING_CHUNK]
            query = "&".join(f"personId={urllib.parse.quote(pid)}" for pid in chunk)
            path = f"/orders/holding?{query}" if query else "/orders/holding"
            status, raw = self._get(path)
            answer = self._expect_ok(status, raw, "holding")
            for person_id, states in answer.items():
                merged.setdefault(person_id, set()).update(states)
        return merged

    def cancel_order(self, *, code: str, by: str, order_key: str | None = None,
                      enrollment_id: str | None = None, detail: str = "") -> dict:
        """Idempotent on `(orderKey, code)`. Raises `ValueError` BEFORE any
        request when `code` is outside `CANCEL_CODES` or neither
        `order_key` nor `enrollment_id` is given — this is a caller bug,
        never something worth a network round trip."""
        if code not in CANCEL_CODES:
            raise ValueError(f"cancel_order: code not in CANCEL_CODES: {code!r}")
        if not order_key and not enrollment_id:
            raise ValueError("cancel_order: requires order_key or enrollment_id")
        if self.dry_run:
            self.writes_skipped += 1
            return {"dryRun": True, "orderKey": order_key, "enrollmentId": enrollment_id}
        body: dict = {"code": code, "by": by, "detail": detail}
        if order_key:
            body["orderKey"] = order_key
        if enrollment_id:
            body["enrollmentId"] = enrollment_id
        status, raw = self._post("/orders/cancel", body)
        return self._expect_ok(status, raw, "cancel_order")

    # --------------------------------------------------------- suppression

    def push_suppression(self, verdicts: list[dict], *, as_of: int) -> dict:
        """Every verdict is an explicit per-person `clear` or `suppressed`
        answer with the `asOf` of the Attio read behind it — a push, never
        a fetch, because a Convex mutation cannot fetch (round two F1,
        G14). Validated fully before any request; a batch over 200
        verdicts is refused rather than silently truncated — chunk it."""
        if len(verdicts) > 200:
            raise ValueError(
                f"push_suppression: {len(verdicts)} verdicts over the 200 batch cap; chunk instead"
            )
        for verdict in verdicts:
            if not verdict.get("personId"):
                raise ValueError(f"push_suppression: verdict missing personId: {verdict!r}")
            if verdict.get("state") not in ("clear", "suppressed"):
                raise ValueError(
                    f"push_suppression: state must be 'clear' or 'suppressed': {verdict!r}"
                )
            observed_at = verdict.get("observedAt")
            if not isinstance(observed_at, int) or isinstance(observed_at, bool):
                raise ValueError(f"push_suppression: observedAt must be int: {verdict!r}")
            reasons = verdict.get("reasons", ())
            if not set(reasons).issubset(SUPPRESSION_REASONS):
                raise ValueError(
                    f"push_suppression: reasons not a subset of SUPPRESSION_REASONS: {verdict!r}"
                )
        if self.dry_run:
            self.writes_skipped += 1
            return {"dryRun": True, "asOf": as_of, "count": len(verdicts)}
        status, raw = self._post("/suppression", {"asOf": as_of, "verdicts": verdicts})
        return self._expect_ok(status, raw, "push_suppression")

    # ------------------------------------------------------------- network

    def network_lookup(self, seat_id: str, kind: str, target: str, by: str) -> dict:
        """`POST /network/lookup` (convex/network.ts, Luka 2026-11-12): for a
        `person` (profile URL or slug), the seat's degree to them and the
        seat's connections who know them; for a `company`, the seat's
        connections who work there. Read-only on LinkedIn, but it spends the
        seat's lookup budget (30 a day), so it runs whatever `dry_run` says.
        Every answer is a 200 whose `status` is ok, cached, refused or failed."""
        status, raw = self._do_request("POST", "/network/lookup",
                                       {"seat": seat_id, "kind": kind, "target": target, "by": by})
        return self._expect_ok(status, raw, "network_lookup")

    # ------------------------------------------------------------- reports

    def report_daily(self, date: str | None = None) -> dict:
        path = "/report/daily"
        if date:
            path += f"?date={urllib.parse.quote(date)}"
        status, raw = self._get(path)
        return self._expect_ok(status, raw, "report_daily")
