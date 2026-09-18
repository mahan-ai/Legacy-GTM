"""
The rule that nothing reaches disk unsanitised, for WPU3b's contract probe
(`context/process/12-linkedin-engine-prd.md` §10.2 WPU3b, §11.2, round two
F10). This is the one gate between a live Unipile response and a file
committed to `tools/linkedin/fixtures/unipile/real/`.

It has to do two things that pull in opposite directions, and get both
right: strip every secret, every real person's identity, and every raw
free-text body that isn't our own probe copy — and, just as load-bearing,
PRESERVE everything that makes a fixture useful as evidence (the envelope
shape, structural ids, status/vocabulary values, timestamps, numbers). A
sanitiser that redacts too eagerly produces fixtures nobody can build
WPU4/WPU5/WPU9 against; one that redacts too little leaks a real person
into git history. `sanitise()` draws that line by key and by shape, never
by guessing. `scan()` re-checks the result the way a second reviewer would —
by pattern, independent of the rules `sanitise()` just applied. `write_fixture`
refuses to write unless both agree the result is clean.

Depends on `tools.linkedin.probe.allowlist` (owned by a different WPU3b
unit, built in parallel) for: `SEAT_PUBLIC_IDENTIFIER` / `SEAT_MEMBER_ID` /
`SEAT_LABEL` (the pinned seat's own identifiers and short name),
`recipient_for(identifier) -> Recipient | None` (a named recipient's row,
carrying its own `.label`), and the two probe copy constants
`PROBE_NOTE_TEXT` / `PROBE_MESSAGE_TEXT`. The import is soft — `allowlist`
is `None` if that module is ever unavailable — which keeps this file
importable and fully testable on its own, and makes every stranger's
identifier a stranger's until the allow-list can be consulted: fail-closed,
never fail-open. Tests patch the module-level `allowlist` name directly
rather than depending on real recipient data (`allowlist.RECIPIENTS` is
deliberately empty until Luka names one — see that module's own docstring).
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

try:
    from . import allowlist  # sibling unit; may not exist yet (see module docstring)
except ImportError:  # pragma: no cover - true only before that unit lands
    allowlist = None  # type: ignore[assignment]


REAL_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "unipile" / "real"


class SanitiserError(Exception):
    """Raised when a fixture would reach disk with something still dirty in
    it. `write_fixture` writes nothing when this is raised — the absence of
    the file on disk IS the refusal (assert that absence, not a message, in
    tests)."""


SECRET_KEYS = frozenset({
    "x-api-key", "api_key", "apikey", "authorization", "cookie", "set-cookie",
    "unipile-signature", "signature", "token", "access_token", "refresh_token",
    "password", "secret",
})
LINK_KEYS = frozenset({"url"})  # hosted-auth style bearer links
# Identity-bearing keys. Anything under one of these is replaced before a
# fixture reaches disk -- with `<ours:{label}>` when the value is the pinned
# seat's or a named recipient's (so our own fixtures stay readable evidence),
# with a stable `<redacted:provider_id:{hash}>` pseudonym when it is an
# id/urn-shaped stranger (so two mentions of the same stranger stay linkable
# inside one fixture without naming anyone), and with a flat
# `<redacted:{key}>` otherwise.
#
# **The v1 half, added 2026-09-18 (run 23).** The v1 shapes carry third-party
# identity under DIFFERENT names than the v2 shapes this file was first
# written against, and a name this set does not know is a name that reaches
# git history intact. A live `GET /api/v1/users/invite/sent` on the throwaway
# seat already returns a pending invitation to a real third party, with that
# person's name (`invited_user`), member id (`invited_user_id`), public slug
# (`invited_user_public_id`) and photo URL
# (`invited_user_profile_picture_url`) -- so this is not a hypothetical. The
# flat `UserRelation` shape (`member_id`, `member_urn`, `connection_urn`,
# `public_profile_url`, `profile_picture_url`) and the chat/message shapes
# (`attendee_provider_id`, `sender_id`, `sender_urn`, `sender_attendee_id`)
# are the same story on their own routes.
PII_KEYS = frozenset({
    # v2-era and generic.
    "name", "first_name", "last_name", "display_name", "username",
    "publicIdentifier", "public_identifier", "profile_url", "headline",
    "occupation", "email", "phone", "attendee_name", "mailbox_urn",
    "organization_urn", "member_urn",
    # v1 InvitationSent (GET /api/v1/users/invite/sent).
    "invited_user", "invited_user_id", "invited_user_public_id",
    "invited_user_description", "invited_user_profile_picture_url",
    "inviter_name", "inviter_id", "inviter_public_identifier",
    "inviter_description",
    # v1 UserRelation (GET /api/v1/users/relations) and UserProfile.
    "member_id", "connection_urn", "public_profile_url",
    "profile_picture_url", "profile_picture_url_large", "background_picture_url",
    "summary", "pronoun", "birthdate", "contact_info",
    # v1 Chat / Message attendees and senders.
    "attendee_provider_id", "attendees_ids", "attendee_id",
    "sender_id", "sender_urn", "sender_attendee_id", "provider_messaging_id",
})
# Free-text message/note bodies. Not one of the constants the unit spec
# names explicitly, but its own concept (rule 5) needs a name too, and
# keeping it a module constant rather than an inline literal makes the
# three key-sets' disjointness checkable (see test_sanitise.py). Anyone's words but our own two probe copy
# constants, which stay verbatim (PRD §5.5's verifier matches on normalised
# text equality, so redacting them would make a fixture useless as evidence).
# `invitation_text` is v1's name for the note on a sent invitation and
# `subject` is v1's name for a chat/InMail subject line: both carry a real
# person's words on any invitation or thread that is not ours.
FREE_TEXT_KEYS = frozenset({
    "text", "message", "body", "invitation_text", "subject", "original",
})

PROVIDER_ID_RE = re.compile(r"^(AC[oq]AA|ADo)[A-Za-z0-9_-]{8,}$")
URN_RE = re.compile(r"urn:li:[a-zA-Z]+:[0-9A-Za-z_-]+")
# LinkedIn's media CDN. Every profile/company picture URL Unipile hands back
# lives here, and such a URL identifies a person on its own (the path segment
# is a stable per-member media id) even when it arrives under a key this file
# has never seen -- an `attachments[].url` on a message, a nested
# `organization.logo`. Matched on the VALUE, independent of the key, so an
# unknown key is not a hole. Checked by `scan()` too, as its own second
# reviewer.
MEDIA_URL_RE = re.compile(r"https?://[A-Za-z0-9.-]*licdn\.com/", re.IGNORECASE)

# Every string this module ever emits as a redaction or a pseudonym starts
# with one of these two prefixes. Checking for that first, before any rule
# runs, is what makes sanitise() idempotent: an already-sanitised leaf is
# left exactly alone on a second pass, rather than re-judged (and possibly
# reclassified) against a key it may not even still make sense under.
_TOKEN_RE = re.compile(r"^<(?:redacted|ours):")

_SECRET_LIKE_KEYS = SECRET_KEYS | LINK_KEYS

# `PII_KEYS` is written with each field's canonical spelling for readability
# (`publicIdentifier` is how Unipile's own live account shape spells it —
# `connection_params.im.publicIdentifier`, decisions.md 2026-09-18 09:49 /
# allowlist.py's `assert_seat` docstring). The match below lowercases the
# INCOMING key before comparing (so `Authorization`/`AUTHORIZATION` all hit
# the same rule) — a set containing one CAMEL-cased member alongside
# otherwise-lowercase ones would silently never match that member against
# its own lowercased self (`"publicIdentifier".lower()` is
# `"publicidentifier"`, which is not the string `"publicIdentifier"`),
# leaving exactly the live account shape's own public identifier
# unredacted. Comparing against a pre-lowered copy of the whole set is what
# makes every spelling in `PII_KEYS`, in any input casing, actually match.
_PII_KEYS_LOWER = frozenset(k.lower() for k in PII_KEYS)

# The subset of `PII_KEYS` that names a PERSON outright, re-checked by
# `scan()` as its own second reviewer. Kept narrower than `PII_KEYS`
# deliberately: `scan()` runs on an already-sanitised structure, so a finding
# here means `sanitise()` failed to fire on a key it owns — a real bug, and
# `write_fixture` refuses to write at all when one appears. Every member is
# also in `PII_KEYS`, so a clean `sanitise()` always tokenises it first.
_SCAN_IDENTITY_KEYS = frozenset(k.lower() for k in {
    "first_name", "last_name", "headline", "public_identifier", "publicIdentifier",
    "member_id", "member_urn", "connection_urn", "public_profile_url",
    "profile_picture_url", "email", "phone",
    "invited_user", "invited_user_id", "invited_user_public_id",
    "invited_user_profile_picture_url",
    "sender_id", "sender_urn", "attendee_provider_id",
})


def _own_label(value: str) -> str | None:
    """`None` whenever `allowlist` is unavailable, or has no opinion — a
    stranger until proven otherwise, never the reverse.

    Checks the pinned seat's own two identifiers first (its
    `public_identifier` and its LinkedIn member id), then falls through to
    `allowlist.recipient_for`, which matches a named recipient by either of
    the same two identifier shapes. Both paths are read through `getattr`
    so a shape this file didn't anticipate degrades to "not ours" instead
    of raising."""
    if allowlist is None:
        return None
    seat_label = getattr(allowlist, "SEAT_LABEL", None) or "seat"
    seat_identifiers = {
        getattr(allowlist, "SEAT_PUBLIC_IDENTIFIER", None),
        getattr(allowlist, "SEAT_MEMBER_ID", None),
    }
    seat_identifiers.discard(None)
    if value in seat_identifiers:
        return seat_label
    recipient_for = getattr(allowlist, "recipient_for", None)
    if callable(recipient_for):
        recipient = recipient_for(value)
        if recipient is not None:
            label = getattr(recipient, "label", None)
            if isinstance(label, str) and label:
                return label
    return None


def pseudonym(value: str) -> str:
    """Deterministic and stable: across runs, and across two occurrences of
    the same value inside one fixture. `<ours:{label}>` for an identifier
    belonging to the pinned seat or a named recipient (looked up through
    `probe.allowlist`); otherwise `<redacted:provider_id:{sha256(value)[:8]}>`,
    so two mentions of the same stranger stay linkable inside one fixture
    without naming anyone."""
    label = _own_label(value)
    if label is not None:
        return f"<ours:{label}>"
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]
    return f"<redacted:provider_id:{digest}>"


def _probe_copy_texts() -> tuple[Any, Any]:
    if allowlist is None:
        return None, None
    return (
        getattr(allowlist, "PROBE_NOTE_TEXT", None),
        getattr(allowlist, "PROBE_MESSAGE_TEXT", None),
    )


def _sanitise_string(value: str, secrets: tuple[str, ...]) -> tuple[str, str | None]:
    """Rules 3 and 4, for a string with no special key context (a list item,
    or a dict value under a key that isn't secret/PII/free-text). Returns
    `(result, rule_name)`; `rule_name` is `None` when nothing changed."""
    if _TOKEN_RE.match(value):
        return value, None
    if PROVIDER_ID_RE.match(value) or URN_RE.search(value):
        return pseudonym(value), "provider_id_or_urn"
    if MEDIA_URL_RE.search(value):
        return "<redacted:media_url>", "media_url"
    for secret in secrets:
        if secret and secret in value:
            return "<redacted:secret>", "secret_substring"
    return value, None


def _sanitise_free_text(value: str, secrets: tuple[str, ...]) -> tuple[str, str | None]:
    """Rule 5, plus rules 3 and 4 ahead of it in the stated order — a probe
    copy constant is never allowed to hide a leaked secret or a real id."""
    if _TOKEN_RE.match(value):
        return value, None
    if PROVIDER_ID_RE.match(value) or URN_RE.search(value):
        return pseudonym(value), "provider_id_or_urn"
    if MEDIA_URL_RE.search(value):
        return "<redacted:media_url>", "media_url"
    for secret in secrets:
        if secret and secret in value:
            return "<redacted:secret>", "secret_substring"
    note_text, message_text = _probe_copy_texts()
    if value == note_text or value == message_text:
        return value, None
    return "<redacted:text>", "free_text"


def _redact_pii(key: str, value: Any) -> tuple[Any, str | None]:
    """Rule 2, for a value sitting under an identity-bearing key
    (`PII_KEYS`). Returns `(result, rule_name)`; `rule_name` is `None` when
    nothing changed.

    Three shapes, three answers, because a fixture is evidence and the
    shape is half of what makes it evidence:

    - a **string** becomes `<ours:{label}>` when it belongs to the pinned
      seat or a named recipient (the throwaway's own identifiers, and each
      named recipient's public identifier plus whatever provider id a
      profile fetch resolved for it this run -- see
      `allowlist.RESOLVED_PROVIDER_IDS`), and a flat `<redacted:{key}>`
      otherwise. Deliberately NOT the hashed `pseudonym()` token a bare
      id-shaped string gets (rule 3): under a named identity key the KEY
      already says what the value was, so linkability buys nothing a
      reader could not already infer, and a flat token is the smaller
      surface.
    - a **list** keeps its list shape, each item redacted by the same rule
      — `attendees_ids: ["ACoAA…"]` must stay a one-item array, or the
      fixture stops being usable as a shape reference at exactly the place
      WPU4 reads it.
    - a **dict** is replaced whole (`contact_info`, an `attendee` object):
      an identity OBJECT has no part that is safe to keep, and recursing
      into it would depend on this file knowing every nested key name —
      which is precisely the assumption the v1 shapes just broke.

    Numbers, booleans and `None` are preserved verbatim: they carry no
    identity and they are the fixture's own type evidence.
    """
    if isinstance(value, str):
        if _TOKEN_RE.match(value):
            return value, None  # already sanitised — idempotency
        if _own_label(value) is not None:
            return pseudonym(value), "pii_key_own"
        return f"<redacted:{key}>", "pii_key"
    if isinstance(value, list):
        results = [_redact_pii(key, item) for item in value]
        rule = next((r for _, r in results if r), None)
        return [v for v, _ in results], rule
    if isinstance(value, dict):
        return f"<redacted:{key}>", "pii_key"
    return value, None


def _sanitise_node(value: Any, secrets: tuple[str, ...], path: str, log: list[str]) -> Any:
    if isinstance(value, dict):
        out: dict[Any, Any] = {}
        for key, child in value.items():
            child_path = f"{path}.{key}"
            lower = key.lower() if isinstance(key, str) else key
            if lower in _SECRET_LIKE_KEYS:
                if isinstance(child, str) and _TOKEN_RE.match(child):
                    out[key] = child  # already sanitised — idempotency
                else:
                    out[key] = "<redacted:secret>"
                    log.append(f"{child_path}: secret_key")
            elif lower in _PII_KEYS_LOWER:
                out[key], rule = _redact_pii(key, child)
                if rule:
                    log.append(f"{child_path}: {rule}")
            elif lower in FREE_TEXT_KEYS and isinstance(child, str):
                result, rule = _sanitise_free_text(child, secrets)
                out[key] = result
                if rule:
                    log.append(f"{child_path}: {rule}")
            else:
                out[key] = _sanitise_node(child, secrets, child_path, log)
        return out
    if isinstance(value, list):
        return [
            _sanitise_node(item, secrets, f"{path}[{i}]", log)
            for i, item in enumerate(value)
        ]
    if isinstance(value, str):
        result, rule = _sanitise_string(value, secrets)
        if rule:
            log.append(f"{path}: {rule}")
        return result
    return value  # numbers, bools, None — preserved verbatim


def sanitise(value: Any, *, secrets: tuple[str, ...] = ()) -> Any:
    """Deep and pure: returns a new structure, never mutates `value`. See
    the module docstring for the five rules and the order they apply in.
    Idempotent — `sanitise(sanitise(x)) == sanitise(x)` — because every
    output token is recognised and left alone on a second pass."""
    return _sanitise_node(value, secrets, "$", [])


def _sanitise_and_log(value: Any, secrets: tuple[str, ...], root: str) -> tuple[Any, list[str]]:
    log: list[str] = []
    result = _sanitise_node(value, secrets, root, log)
    return result, log


def scan(value: Any, *, secrets: tuple[str, ...] = ()) -> list[str]:
    """Runs over an ALREADY sanitised structure. `[]` means clean. Five
    checks, deliberately independent of the rules `sanitise()` just applied
    (a second reviewer, not a replay of the first): an exact secret
    substring, a surviving `PROVIDER_ID_RE` / `URN_RE` hit that isn't one of
    our own tokens, a surviving LinkedIn media URL, a secret-like key whose
    value isn't a redaction token, and an IDENTITY key (`_SCAN_IDENTITY_KEYS`
    — the v1 names that carry a real person: `invited_user`,
    `invited_user_id`, `member_id`, `headline`, …) whose value is still a
    plain string rather than a token."""
    findings: list[str] = []
    _scan_node(value, "$", secrets, findings)
    return findings


def _scan_node(value: Any, path: str, secrets: tuple[str, ...], findings: list[str]) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}"
            lower = key.lower() if isinstance(key, str) else key
            if lower in _SECRET_LIKE_KEYS:
                if not (isinstance(child, str) and _TOKEN_RE.match(child)):
                    findings.append(f"{child_path}: secret key not redacted")
            elif lower in _SCAN_IDENTITY_KEYS:
                if isinstance(child, str) and not _TOKEN_RE.match(child):
                    findings.append(f"{child_path}: identity key not redacted")
            _scan_node(child, child_path, secrets, findings)
        return
    if isinstance(value, list):
        for i, item in enumerate(value):
            _scan_node(item, f"{path}[{i}]", secrets, findings)
        return
    if isinstance(value, str):
        for secret in secrets:
            if secret and secret in value:
                findings.append(f"{path}: contains a raw secret")
                break
        if not _TOKEN_RE.match(value):
            if PROVIDER_ID_RE.match(value) or URN_RE.search(value):
                findings.append(f"{path}: looks like a provider id or urn")
            elif MEDIA_URL_RE.search(value):
                findings.append(f"{path}: looks like a LinkedIn media URL")


def _validate_name(name: str) -> None:
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        raise SanitiserError(f"fixture name must not contain a path separator: {name!r}")


def write_fixture(
    name: str,
    *,
    call: str,
    status: int,
    headers: dict,
    body: Any,
    note: str,
    observations: list[str] | None = None,
    secrets: tuple[str, ...] = (),
    directory: Path = REAL_DIR,
) -> Path:
    """sanitise -> scan -> write. Production callers (the probe itself)
    must never pass `directory=` — `REAL_DIR` is the module constant that
    makes that the only place this package ever writes. The parameter
    exists solely so tests can redirect the write into a
    `tempfile.TemporaryDirectory` instead.

    Raises `SanitiserError` and writes nothing — no file appears at all —
    if `name` contains a path separator, or if `scan()` finds anything
    dirty in the sanitised result. The envelope matches the convention
    already on disk under `fixtures/unipile/live/`, with `_redactions`
    added: a "<dotted path>: <rule>" audit trail of every value `sanitise()`
    changed, so a fixture explains its own scars."""
    _validate_name(name)
    sanitised_headers, log_headers = _sanitise_and_log(headers, secrets, "headers")
    sanitised_body, log_body = _sanitise_and_log(body, secrets, "body")
    findings = scan({"headers": sanitised_headers, "body": sanitised_body}, secrets=secrets)
    if findings:
        raise SanitiserError(f"refusing to write {name!r}: " + "; ".join(findings))

    envelope = {
        "_source": "live-probe",
        "_captured": date.today().isoformat(),
        "_call": call,
        "_note": note,
        "status": status,
        "headers": sanitised_headers,
        "body": sanitised_body,
        "_observations": list(observations) if observations else [],
        "_redactions": log_headers + log_body,
    }
    filename = name if name.endswith(".json") else f"{name}.json"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / filename
    path.write_text(json.dumps(envelope, indent=2) + "\n")
    return path
