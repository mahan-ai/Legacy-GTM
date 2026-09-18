"""
tools/linkedin/probe/http.py — WPU3b's injectable network seam: a thin
`urllib` wrapper over the Unipile **v1** API, modelled on
`tools/finder/http.py`'s `Transport` pattern so `contract.py` never touches
the network directly and every test in this package can hand it a fake
transport instead.

**v1 vs v2, settled live on 2026-09-18 (run 23, decisions.md 14:20).** An
earlier draft of this file (and of `convex/unipile.ts`) built Unipile *v2*
routes — the account id as a PATH segment,
`/api/v1/{account_id}/users/me/relation-requests` and friends — on the
belief, written into this file's own docstring at the time, that "v2 is
only a docs label for the newer object shapes, not a URL segment". That
was wrong, and `tools/linkedin/runs/2026-09-18-wpu3b-23.json` is the
evidence: every one of those six routes came back `404 Cannot GET` on our
live DSN. The facts, verified:

- **Unipile v2 is a genuinely separate API**: base
  `https://api.unipile.com/v2`, account id in the path, beta, its own
  organisation and its own key. Our key answers `401
  api/invalid_credentials` there. We are not on it.
- **We are a v1 tenant.** Base URL is `UNIPILE_DSN` (which already carries
  `https://` and the port — see `normalize_base_url`) + `/api/v1`. Auth is
  the `X-API-KEY` header. The account is selected with `account_id` as a
  **query parameter** on GET/DELETE and a **body field** on POST — never as
  a path segment.

Every route builder below therefore states, in its own docstring, the
Unipile v1 reference page it was verified against
(https://developer.unipile.com/llms.txt indexes them; appending `.md` to a
reference URL returns markdown). Nothing here is copied from
`convex/unipile.ts` any more — that file carried the same v2 mistake, and
the reference is the source of truth until the live run replaces it with
an observation.

**Why this exists separately from `convex/unipile.ts`.** That file is the
engine's own transport, built for the Convex runtime (`fetch`, no `urllib`)
and reached only once WPU9's facade calls it. This probe runs BEFORE any of
that exists, from a plain Python 3 stdlib process, to pin what the live
Unipile v1 surface actually looks like.

**Never retries.** `urllib_transport` makes exactly one HTTP attempt no
matter the status it gets back. A retried write is the double-send PRD §5.5
forbids (this probe has no idempotency key or write-ahead record to make a
second attempt safe), and a retried read would silently spend this
package's tiny read budget twice. Callers that want a retry policy build
one in `contract.py`, over the budget-aware layer in `allowlist.py` — never
here.

**Never raises.** A DNS failure, a connection reset, a socket timeout or a
TLS failure all come back as `Response(status=0, error=<str>)`, the same
shape every other stop condition uses, so the caller never needs a
try/except around a transport call — it inspects `status` and `error`
exactly like it inspects a 4xx or 5xx from Unipile itself.

**The API key rides in headers only.** It is never interpolated into a URL,
never appears in `repr(ProbeClient)`, and is never logged by anything in
this file.
"""
from __future__ import annotations

import json
import secrets as _secrets
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import quote, urlencode

# The only prefix this package speaks. Verified live 2026-09-18 (run 23 plus
# the follow-up hand probe): `/api/v1/accounts` 200s, every `/api/v2/*` and
# every account-in-path `/api/v1/{account_id}/*` route 404s.
API_PREFIX = "/api/v1"

USER_AGENT = "gtm-hub-linkedin-probe/1.0 (+https://naironai.com)"


@dataclass(frozen=True)
class Response:
    """The one shape every call in this package returns, whether it came
    back from a real socket or a fake transport in a test.

    `status == 0` is the sentinel for "no HTTP response at all" — a network
    failure, not an HTTP error the server sent on purpose — and `error`
    carries the reason text only in that case; a real HTTP response, even a
    4xx or 5xx, always leaves `error` at its default `""`.
    """

    status: int
    body: dict | list | None
    text: str
    headers: dict[str, str]
    error: str = ""


@dataclass(frozen=True)
class Multipart:
    """A `multipart/form-data` request body.

    Unipile v1 takes JSON on `POST /users/invite` but **multipart/form-data**
    on both chat writes (`POST /chats`, `POST /chats/{chat_id}/messages`) —
    those two endpoints also accept binary attachments, and their reference
    pages declare no JSON variant. Rather than have `ProbeClient.call()`
    guess an encoding from the route, the route builder says which it wants
    by returning either a plain `dict` (JSON) or this wrapper.

    It stays a structured object all the way through `ProbeClient.call()`
    into the transport, and is only flattened to bytes inside
    `urllib_transport` — so a fake transport in a test can inspect
    `body.fields` field-by-field exactly the way it inspects a JSON dict,
    and never has to parse a multipart blob to assert what a write carried.

    A list value is encoded as one repeated part per item (`attendees_ids`
    twice for two attendees), which is the conventional form-data encoding
    for an array field. **Ambiguous in the reference**: Unipile's own
    reference page for `POST /chats` declares `attendees_ids` as
    `array[string]` without showing the wire encoding, so whether it wants
    repeated `attendees_ids` parts or `attendees_ids[]` is not settled on
    paper — the live run settles it, and a 4xx naming that field is the
    signal to try the bracketed spelling.
    """

    fields: dict[str, object] = field(default_factory=dict)


# A transport is anything shaped like `urllib_transport`'s signature — real
# or a test double. `ProbeClient` never cares which.
Transport = Callable[..., Response]


def normalize_base_url(dsn: str) -> str:
    """Accepts a DSN as either a bare `host:port` or a value that already
    carries a scheme, and never doubles the scheme either way.

    The real `.env` `UNIPILE_DSN` already includes `https://` (part-A
    finding) — prepending `https://` unconditionally, the way an earlier
    draft of the engine's own transport once did, builds
    `https://https://host:port` and fails every call outright.
    """
    trimmed = dsn.strip()
    lowered = trimmed.lower()
    if lowered.startswith("http://") or lowered.startswith("https://"):
        return trimmed
    return f"https://{trimmed}"


def _parse_body(raw: str) -> dict | list | None:
    """A response that is not valid JSON, or whose JSON is neither an
    object nor an array (a bare string, number, `null`), parses to `None`
    — the caller reads that as an unreadable body, never crashes on it."""
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return None
    return parsed if isinstance(parsed, (dict, list)) else None


def _lower_headers(pairs) -> dict[str, str]:
    return {str(name).lower(): str(value) for name, value in pairs}


def encode_multipart(body: Multipart) -> tuple[bytes, str]:
    """`(payload, content_type)` for a `multipart/form-data` body.

    Text parts only — this probe never uploads an attachment, and a binary
    part would need a filename and a per-part content type this package has
    no use for. Every value is rendered with `str()`; a list value becomes
    one repeated part per item (see `Multipart`'s own docstring on why that
    encoding is the ambiguous half of the two chat writes).
    """
    boundary = "----gtm-hub-probe-" + _secrets.token_hex(16)
    chunks: list[bytes] = []
    for name, value in body.fields.items():
        items = value if isinstance(value, (list, tuple)) else [value]
        for item in items:
            if item is None:
                continue
            chunks.append(f"--{boundary}\r\n".encode("utf-8"))
            chunks.append(
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8")
            )
            chunks.append(f"{item}\r\n".encode("utf-8"))
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def urllib_transport(method: str, url: str, headers: dict, body: dict | Multipart | None = None,
                      *, timeout: int = 30) -> Response:
    """The real transport: one `urllib.request` call, never retried.

    Returns `Response(status=0, error=...)` on a `URLError` (DNS, connection
    refused, TLS handshake failure — `ssl.SSLError` is a subclass of
    `OSError`, caught below), on a socket timeout, or on any other
    `OSError` reaching the socket layer — instead of letting the exception
    propagate, which is what makes every caller's error handling uniform
    whether the failure was a bad status code or no response at all.

    A `Multipart` body is encoded here, not in `ProbeClient.call()`, because
    the `Content-Type` header has to carry the same boundary the payload was
    built with — one place generates both, so they cannot drift.
    """
    sent_headers = dict(headers)
    if isinstance(body, Multipart):
        payload, content_type = encode_multipart(body)
        sent_headers["Content-Type"] = content_type
    elif body is not None:
        payload = json.dumps(body).encode("utf-8")
        sent_headers.setdefault("Content-Type", "application/json")
    else:
        payload = None
    request = urllib.request.Request(url, data=payload, headers=sent_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return Response(
                status=resp.status,
                body=_parse_body(raw),
                text=raw,
                headers=_lower_headers(resp.headers.items()),
            )
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace") if error.fp else ""
        resp_headers = _lower_headers(error.headers.items()) if error.headers else {}
        return Response(status=error.code, body=_parse_body(raw), text=raw, headers=resp_headers)
    except urllib.error.URLError as error:
        return Response(status=0, body=None, text="", headers={}, error=str(error.reason))
    except OSError as error:
        # Covers socket.timeout (an OSError alias since Python 3.10) and any
        # other socket-layer failure (including ssl.SSLError) that is not
        # wrapped in a URLError by this platform's urllib.
        return Response(status=0, body=None, text="", headers={}, error=str(error))


def format_route(route: tuple) -> str:
    """One human-readable `METHOD /path?query` line for a route tuple, for
    `--plan`'s own output (`contract.py`). Query values are rendered as-is,
    NOT percent-encoded: this string is for a human to eyeball the v1 route
    table before a live run, and a plan-time placeholder like
    `{account_id}` must stay readable rather than become `%7Baccount_id%7D`.
    There are no secrets in a Unipile v1 path or query — the API key rides
    in a header — so nothing here needs redacting.
    """
    method, path, query, body = route
    line = f"{method} {path}"
    if query:
        rendered = "&".join(f"{k}={v}" for k, v in query.items() if v is not None)
        if rendered:
            line = f"{line}?{rendered}"
    if isinstance(body, Multipart):
        line = f"{line}  [multipart: {', '.join(body.fields)}]"
    elif isinstance(body, dict):
        line = f"{line}  [json: {', '.join(body)}]"
    return line


class ProbeClient:
    """Builds the URL and headers for one Unipile v1 call and hands it to a
    transport. Carries no policy of its own — no retries, no budget
    checks, no allow-list enforcement; those live in `allowlist.py` and
    `contract.py`, one layer up.

    `account_id` is data this client carries so every route builder can put
    it where v1 wants it — a query parameter on a GET/DELETE, a body field
    on a POST — and never in the path.
    """

    def __init__(self, base_url: str, api_key: str, account_id: str,
                 transport: Transport = urllib_transport) -> None:
        self._base_url = normalize_base_url(base_url)
        self._api_key = api_key
        self.account_id = account_id
        self._transport = transport

    def call(self, method: str, path: str, *, query: dict | None = None,
              body: dict | Multipart | None = None) -> Response:
        url = f"{self._base_url}{path}"
        if query:
            non_none = {k: v for k, v in query.items() if v is not None}
            if non_none:
                url = f"{url}?{urlencode(non_none)}"
        headers = {
            "X-API-KEY": self._api_key,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }
        if isinstance(body, Multipart):
            # The transport owns this header for a multipart body: it has to
            # carry the boundary the payload is actually built with.
            headers.pop("Content-Type")
        return self._transport(method, url, headers, body)

    def __repr__(self) -> str:
        # Deliberately omits `_api_key` — never in repr, per this file's
        # module docstring and the unit's own instructions.
        return (f"ProbeClient(base_url={self._base_url!r}, "
                f"account_id={self.account_id!r})")

    # -----------------------------------------------------------------
    # Account-scoped v1 routes. The account id is a QUERY param on a
    # GET/DELETE and a BODY field on a POST — never a path segment (see
    # the module docstring's v1/v2 finding). Each returns
    # (method, path, query, body); nothing here calls `.call()` —
    # `contract.py` does that, so a test can inspect the tuple without a
    # live client.
    # -----------------------------------------------------------------

    def route_profile(self, identifier: str, notify: bool = False):
        """GET /api/v1/users/{identifier}?account_id=&notify=

        Verified against
        https://developer.unipile.com/reference/userscontroller_getprofilebyidentifier.md
        — `identifier` is "Provider's internal ID or public ID of requested
        user" (so `lukaeric` works, and so does an `ACoAA…` provider id),
        `account_id` is a REQUIRED query param, `notify` is optional. The
        LinkedIn `UserProfile` response is what carries the `provider_id`
        every write route below needs; it is never typed by hand.
        """
        path = f"{API_PREFIX}/users/{quote(identifier, safe='')}"
        # Stored as the lowercase JSON-style string, not the Python bool,
        # so `urlencode` renders exactly "notify=false"/"notify=true" —
        # never Python's "notify=False".
        query = {"account_id": self.account_id, "notify": "true" if notify else "false"}
        return ("GET", path, query, None)

    def route_relations(self, limit: int | None = None, cursor: str | None = None):
        """GET /api/v1/users/relations?account_id=&limit=&cursor=

        Verified against
        https://developer.unipile.com/reference/userscontroller_getrelations.md
        — `account_id` required; `limit` (1–1000) and `cursor` optional.
        Answers with `UserRelationsList`, whose items are FLAT (`member_id`,
        `member_urn`, `public_identifier`, `created_at`), not nested under a
        `user` object the way the v2 shape was.
        """
        path = f"{API_PREFIX}/users/relations"
        return ("GET", path, {"account_id": self.account_id, "limit": limit,
                               "cursor": cursor}, None)

    def route_invitations_sent(self, limit: int | None = None, cursor: str | None = None):
        """GET /api/v1/users/invite/sent?account_id=&limit=&cursor=

        Verified against
        https://developer.unipile.com/reference/userscontroller_listalluserinvitationssent.md
        — `account_id` required; `limit` (1–250) and `cursor` optional.
        Answers with `InvitationList` of flat `InvitationSent` items
        (`id`, `invited_user`, `invited_user_id`, `invited_user_public_id`,
        `date`, `parsed_datetime`, `invitation_text`, `inviter`,
        `specifics`) and a `cursor`. The reference DOES document a cursor
        here, which is half of PRD Q7; the other half is whether the live
        response actually carries one, which only the live run settles.
        """
        path = f"{API_PREFIX}/users/invite/sent"
        return ("GET", path, {"account_id": self.account_id, "limit": limit,
                               "cursor": cursor}, None)

    def route_chats(self, limit: int | None = None, cursor: str | None = None,
                     after: str | None = None):
        """GET /api/v1/chats?account_id=&limit=&cursor=&after=

        Verified against
        https://developer.unipile.com/reference/chatscontroller_listallchats.md
        — every param is OPTIONAL here, `account_id` included (it takes a
        comma-separated list of Unipile account ids). That is exactly why
        this route cannot be used to prove a seat exists: an unknown or
        empty `account_id` still 200s with an empty list. Confirm a seat
        through `route_account_get` instead.
        """
        path = f"{API_PREFIX}/chats"
        return ("GET", path, {"account_id": self.account_id, "limit": limit,
                               "cursor": cursor, "after": after}, None)

    def route_chat_messages(self, chat_id: str, limit: int | None = None,
                              cursor: str | None = None):
        """GET /api/v1/chats/{chat_id}/messages?limit=&cursor=

        Verified against
        https://developer.unipile.com/reference/chatscontroller_listchatmessages.md
        — `chat_id` is the only path param and there is NO `account_id`
        param on this route at all (the chat id already identifies the
        account it belongs to). `limit` (1–250) and `cursor` optional.
        """
        path = f"{API_PREFIX}/chats/{quote(chat_id, safe='')}/messages"
        return ("GET", path, {"limit": limit, "cursor": cursor}, None)

    def route_send_invitation(self, provider_id: str, message: str | None = None):
        """POST /api/v1/users/invite — JSON {account_id, provider_id, message?}

        Verified against
        https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
        — `application/json`; `provider_id` ("It has to be the provider's
        id") and `account_id` both REQUIRED in the body; `message` optional
        and capped at 300 characters. Answers `UserInvitationSent`
        (`object`, `invitation_id`, optional `usage`).
        """
        path = f"{API_PREFIX}/users/invite"
        body: dict = {"account_id": self.account_id, "provider_id": provider_id}
        # "message" ONLY when non-empty — an empty string is not the same as
        # omission, and there is no "send blank" flag (PRD §7.1).
        if message:
            body["message"] = message
        return ("POST", path, None, body)

    def route_withdraw_invitation(self, invitation_id: str):
        """DELETE /api/v1/users/invite/sent/{invitation_id}?account_id=

        Verified against
        https://developer.unipile.com/reference/userscontroller_cancelinvitation.md
        — a DELETE (the v2 draft had this as a POST to a `/cancel`
        sub-route, which does not exist on v1); `invitation_id` in the path,
        `account_id` a required query param. Answers
        `{"object": "InvitationCanceled"}` with no id of its own.
        """
        path = f"{API_PREFIX}/users/invite/sent/{quote(invitation_id, safe='')}"
        return ("DELETE", path, {"account_id": self.account_id}, None)

    def route_start_chat(self, provider_id: str, text: str):
        """POST /api/v1/chats — multipart/form-data {account_id, attendees_ids, text}

        Verified against
        https://developer.unipile.com/reference/chatscontroller_startnewchat.md
        — `multipart/form-data`; `account_id` and `attendees_ids` (array,
        min 1) REQUIRED, `text` optional. There is no inbox in the v1 route
        at all: the v2 draft's `/inboxes/{inbox}/chats/send` path has no v1
        equivalent. Answers `ChatStarted` (`object`, `chat_id`,
        `message_id`).
        """
        path = f"{API_PREFIX}/chats"
        body = Multipart({"account_id": self.account_id,
                           "attendees_ids": [provider_id],
                           "text": text})
        return ("POST", path, None, body)

    def route_send_message(self, chat_id: str, text: str):
        """POST /api/v1/chats/{chat_id}/messages — multipart/form-data {text}

        Verified against
        https://developer.unipile.com/reference/chatscontroller_sendmessageinchat.md
        — `multipart/form-data`; `text` is the only REQUIRED field and
        `account_id` is optional on this route (the chat id already names
        the account), so it is deliberately not sent. Answers `MessageSent`
        (`object`, `message_id`).
        """
        path = f"{API_PREFIX}/chats/{quote(chat_id, safe='')}/messages"
        return ("POST", path, None, Multipart({"text": text}))


# -----------------------------------------------------------------------
# Organisation-level v1 routes — no `account_id` anywhere in them. Free
# functions, since there is no account to scope them to.
# -----------------------------------------------------------------------

def route_accounts_list(limit: int | None = None, cursor: str | None = None):
    """GET /api/v1/accounts?limit=&cursor=

    Verified against
    https://developer.unipile.com/reference/accountscontroller_listaccounts.md
    (and live: this route 200s on our DSN today). Answers `AccountList`
    with `object` and `items` required. The live response ALSO carries
    `cursor`, `total_count` and `status_counts`, none of which the
    reference documents — see `taxonomy.py`, where those three paths are
    marked inferred for exactly that reason.
    """
    return ("GET", f"{API_PREFIX}/accounts", {"limit": limit, "cursor": cursor}, None)


def route_account_get(account_id: str):
    """GET /api/v1/accounts/{id}

    Verified against
    https://developer.unipile.com/reference/accountscontroller_getaccountbyid.md
    (and live: 200s on our DSN). Answers one `Account`: `object`, `type`,
    `id`, `name`, `created_at`, `connection_params`, `groups`, `sources`
    (each `{id, status}`). Unlike `/chats`, this route DOES 404 on an
    unknown id — which is what makes it, not `/chats`, the seat check.
    """
    path = f"{API_PREFIX}/accounts/{quote(account_id, safe='')}"
    return ("GET", path, None, None)


def route_webhooks_list(limit: int | None = None, cursor: str | None = None):
    """GET /api/v1/webhooks?limit=&cursor=

    Verified against
    https://developer.unipile.com/reference/webhookscontroller_listwebhooks.md
    — organisation-level, no `account_id`; `limit` (1–250) and `cursor`
    optional. Answers `WebhookList` of `Webhook` items.

    **This is a SUBSTITUTION, recorded in every run report.** The plan used
    to carry a `GET /webhooks/conversations/` row, taken from PRD §10.2
    WPU3b's own spec for the v2 surface. That route does not exist on v1 at
    all — Unipile's v1 reference has no webhook delivery-log endpoint of
    any kind. `GET /webhooks` is the nearest real v1 route: it pins the
    webhook REGISTRATION shape (which WPU6's ingress reads) rather than the
    DELIVERY-LOG shape (which WPU12 stage 0 test 11 wanted), so the
    delivery-log shape stays genuinely unpinned and is reported as such
    rather than quietly marked answered.
    """
    return ("GET", f"{API_PREFIX}/webhooks", {"limit": limit, "cursor": cursor}, None)
