"""
WPU3b unit "U3: the taxonomy differ (real vs inferred)".

`context/process/12-linkedin-engine-prd.md` §10.2 WPU3b, §11.2 (Q5, Q7, Q10,
Q14), round-one review F15, round-two review F10.

**The one job this file does.** WPU3 built 36 INVENTED fixtures under
`tools/linkedin/fixtures/unipile/` from documentation and prior art, before
any live call had ever been made. WPU3b's contract-validation probe (a
sibling module, `tools/linkedin/probe/contract.py`, owned by a different
unit of this same package) pins real, sanitised Unipile responses under
`tools/linkedin/fixtures/unipile/real/`. Something has to say, field by
field, where the two disagree — that is this module, and nothing else in
the package does it.

**This module re-runs WPU3's error taxonomy against real fixtures ITSELF,
in Python, by diffing pinned real responses against the invented fixture
that stands for the same call.** The PRD's own acceptance list for WPU3b
still names `npx vitest run --config tools/linkedin/vitest.config.ts errors`
as a command to run. That command is NOT superseded by this module and this
module does NOT replace it: it stays exactly what it always was, a
regression check that WPU3's 36 top-level invented fixtures are still
loadable and `errors.ts`'s classifier still agrees with itself on them.
Nothing in `tools/linkedin/convex/` is read, imported, or touched by this
file (guardrail: no edits to `errors.test.ts`) — the actual "does reality
match the fixture" comparison happens here, in Python, against the SAME
invented fixture files that vitest command also exercises.

**What this module is not.** It makes no network call and writes nothing to
disk — Python 3.14 standard library only (`json`, `pathlib`, `dataclasses`).
It does not decide whether the probe may run, is not allow-listed, and does
not enforce a budget — that is `tools/linkedin/probe/contract.py`'s job, and
this module has no opinion on it. It does not write the run report or edit
the PRD; the caller that already owns those files does that, using this
module's `run_taxonomy()` and `answers()` return values as its evidence. It
does not know about `tools/linkedin/probe/reasons.py`'s `probe:` vocabulary
either, on purpose — that file's `probe:no_real_fixture` and
`probe:shape_mismatch` codes are for the CALLER to attach to this module's
plain `missing_keys` list and `Diff` objects respectively; importing them
here would only add a coupling this module does not need to do its one job.

**Reading the fixture envelope.** Every fixture under both directories (see
`fixtures/unipile/live/*.json`, WPU3b's own already-pinned examples, and
`fixtures/unipile/*.json`, WPU3's inferred set) shares one envelope shape:
`{"status": <http status int>, "headers": {...}, "body": {...}, "_source":
"...", ...other "_"-prefixed provenance...}`. `paths_of` reads exactly
`status`, `headers` and `body` — every other top-level key in a real
fixture happens to start with `_` (`_source`, `_captured`, `_call`, `_note`,
`_observations`), so the generic "skip any key starting with `_`" rule
below is simultaneously the whole envelope-provenance rule and nothing
more specific needs to exist for it.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterator

# ---------------------------------------------------------------------------
# Fixture locations.
# ---------------------------------------------------------------------------

# WPU3's 36 invented fixtures — built from documentation and prior art,
# before any live call existed. Read-only, never written here.
INFERRED_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "unipile"

# WPU3b's own pinned, sanitised real responses. May be partially or
# entirely empty at any given run — Mahan's throwaway seat connecting is a
# calendar dependency, not an engineering one (PRD §10.1). Read-only, never
# written here: pinning a real fixture is `contract.py`'s job.
REAL_DIR = INFERRED_DIR / "real"


# ---------------------------------------------------------------------------
# Expectation: one row of "what a real call should look like next to its
# invented stand-in".
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Expectation:
    """One taxonomy row: an inferred fixture, its real counterpart, and the
    dotted paths the engine actually reads off that response.

    `inferred` and `real` are file NAMES, not paths (joined with
    `INFERRED_DIR` / `REAL_DIR` by the caller that loads them). An empty
    string is a deliberate sentinel, not a missing value:

    - `inferred == ""` means WPU3 never invented a fixture for this call at
      all (`accounts_list`, `rate_limits`) — there is nothing to diff
      against, only the real body's own shape to check against `must_have`.
    - `real == ""` means this row has no SINGLE dedicated real fixture to
      load (`rate_limits`: "vs headers of any live response" — the signal
      is scattered across whichever real fixtures a given run happened to
      pin, not one file). `run_taxonomy` skips such rows entirely rather
      than ever reporting them "missing"; `answers()` derives their
      question directly from whatever is in `present`.

    `must_have` paths are relative to the FIXTURE ENVELOPE `paths_of`
    produces (see the module docstring) — so a field the engine reads as
    `result.data.status` after `unipile.ts` unwraps the response body is
    written here as `"body.status"`, never bare `"status"` (which would
    collide with the envelope's own HTTP status code at the top level).
    """

    key: str
    inferred: str
    real: str
    must_have: tuple[str, ...]
    question: str | None
    # Subset of `must_have` the Unipile v1 REFERENCE does not settle: a
    # field it documents but does not mark required, a field it omits
    # entirely that we have nonetheless seen live, or a nested shape it
    # declares as varying by provider. Every `Diff` on one of these paths
    # is stamped `basis="inferred"` (see `Diff.basis`) and, when the path
    # is simply absent from the real body, is reported `major` rather than
    # `blocker` — our own inference being wrong is not the same event as a
    # documented contract being violated, and the live run is what settles
    # it either way.
    inferred_paths: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# The v1 expectation table.
# ---------------------------------------------------------------------------
#
# **Rewritten 2026-09-18 (run 23) from Unipile's own v1 reference, not from
# `convex/unipile.ts`.** The previous table encoded what that file read off
# the *v2* shapes — `items[].user.id` on a relations page, `member_urn` on a
# profile, `SentInvitation.type` — and every route those shapes belonged to
# 404'd on our live tenant. A differ whose "expected" side is a shape the API
# never sends reports noise, not contract diffs, so the expected side here is
# now the v1 reference response schema for each call, verified page by page:
#
#   accounts_list  https://developer.unipile.com/reference/accountscontroller_listaccounts.md
#   account_get    https://developer.unipile.com/reference/accountscontroller_getaccountbyid.md
#   profile        https://developer.unipile.com/reference/userscontroller_getprofilebyidentifier.md
#   relations      https://developer.unipile.com/reference/userscontroller_getrelations.md
#   invites_sent   https://developer.unipile.com/reference/userscontroller_listalluserinvitationssent.md
#   invite_ok      https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
#   chats          https://developer.unipile.com/reference/chatscontroller_listallchats.md
#   chat_messages  https://developer.unipile.com/reference/chatscontroller_listchatmessages.md
#   start_chat     https://developer.unipile.com/reference/chatscontroller_startnewchat.md
#   send_message   https://developer.unipile.com/reference/chatscontroller_sendmessageinchat.md
#   webhooks       https://developer.unipile.com/reference/webhookscontroller_listwebhooks.md
#
# A `must_have` path is a field that reference marks REQUIRED and the engine
# reads. A path the reference leaves open — documented but optional,
# undocumented but observed live, or inside a shape the reference says varies
# by provider — is still in `must_have` (the engine still reads it) but is
# ALSO named in `inferred_paths`, so every Diff about it says plainly that the
# expectation is ours rather than Unipile's. Nothing here is guessed silently.
#
# `inferred` names WPU3's invented v2-era fixture where one exists. Keeping
# those as the comparison side is the point of this package: the diff between
# the v2 fixture WPU4/WPU5/WPU9 were sized against and the v1 reality is
# exactly the re-estimate input the run report carries.
EXPECTATIONS: tuple[Expectation, ...] = (
    Expectation(
        key="accounts_list",
        inferred="",  # WPU3 never invented a fixture for a populated account list.
        real="accounts_list.json",
        must_have=("body.object", "body.items", "body.cursor",
                   "body.total_count", "body.status_counts"),
        # The reference's AccountList requires only `object` and `items`, and
        # documents NO cursor/total_count/status_counts at all -- but the live
        # response (part A, and the real fixture on disk) carries all three.
        inferred_paths=("body.cursor", "body.total_count", "body.status_counts"),
        question=None,
    ),
    Expectation(
        key="account_get",
        inferred="account_running.json",
        real="account_get.json",
        must_have=(
            "body.object",
            "body.id",
            "body.type",
            "body.name",
            "body.created_at",
            "body.groups",
            "body.connection_params",
            "body.sources",
            "body.sources[].id",
            "body.sources[].status",
            # The seat pin's own read (`allowlist.assert_seat`). The reference
            # says `connection_params` "varies by account type" and documents
            # no LinkedIn sub-shape, so this exact path is ours, verified live
            # in part A rather than on paper.
            "body.connection_params.im.publicIdentifier",
        ),
        inferred_paths=("body.connection_params.im.publicIdentifier",),
        question=None,
    ),
    Expectation(
        key="profile",
        inferred="profile_third_degree.json",
        real="profile_recipient_a.json",
        must_have=(
            "body.object",
            "body.provider_id",
            "body.public_identifier",
            "body.first_name",
            "body.last_name",
            "body.headline",
            "body.network_distance",
        ),
        # The LinkedIn variant's required list is object/provider/provider_id/
        # public_identifier/first_name/last_name/headline/websites;
        # `network_distance` is documented but NOT required. There is no
        # `member_urn` on the v1 profile at all (PRD Q14 -- see `_answer_q14`).
        inferred_paths=("body.network_distance",),
        question="Q14",
    ),
    Expectation(
        key="relations",
        inferred="relations_page.json",
        real="relations_page.json",
        must_have=(
            "body.object",
            "body.items",
            "body.cursor",
            "body.items[].object",
            "body.items[].member_id",
            "body.items[].member_urn",
            "body.items[].public_identifier",
            "body.items[].first_name",
            "body.items[].created_at",
        ),
        # UserRelation's items are FLAT on v1 -- no `id`, no nested `user`
        # object. Every path above is in the reference's own required list.
        question="Q14",
    ),
    Expectation(
        key="invites_sent",
        inferred="invites_sent_page.json",
        real="invitations_sent_page.json",
        must_have=(
            "body.object",
            "body.items",
            "body.cursor",
            "body.items[].object",
            "body.items[].id",
            "body.items[].invited_user",
            "body.items[].invited_user_id",
            "body.items[].invited_user_public_id",
            "body.items[].date",
            "body.items[].parsed_datetime",
            "body.items[].invitation_text",
        ),
        # Flat again: no `type` field anywhere on v1's InvitationSent (the v2
        # shape's `type: sent|received` is gone -- sent and received are two
        # different routes here), and no nested `user`.
        question="Q7",
    ),
    Expectation(
        key="invite_ok",
        inferred="invite_ok.json",
        real="invite_ok_with_note.json",
        must_have=("body.object", "body.invitation_id", "body.usage"),
        # `usage` is documented as OPTIONAL on UserInvitationSent -- its
        # absence on one send is not evidence it never populates (Q5).
        inferred_paths=("body.usage",),
        question="Q5",
    ),
    Expectation(
        key="start_chat",
        inferred="start_chat_ok.json",
        real="start_chat_ok.json",
        must_have=("body.object", "body.chat_id", "body.message_id"),
        question=None,
    ),
    Expectation(
        key="send_message",
        inferred="send_message_ok.json",
        real="send_message_ok.json",
        must_have=("body.object", "body.message_id"),
        question=None,
    ),
    Expectation(
        key="chats",
        inferred="",  # WPU3 never invented a chat-list fixture.
        real="chats_list.json",
        must_have=(
            "body.object",
            "body.items",
            "body.cursor",
            "body.items[].object",
            "body.items[].id",
            "body.items[].account_id",
            "body.items[].provider_id",
            "body.items[].attendee_provider_id",
            "body.items[].timestamp",
        ),
        # `attendee_provider_id` is documented on Chat but not in its required
        # list; it is also the field a 1:1 thread is matched to a recipient by,
        # which is why it is checked at all.
        inferred_paths=("body.items[].attendee_provider_id",),
        question=None,
    ),
    Expectation(
        key="chat_messages",
        inferred="messages_page_inbound_reply.json",
        real="chat_messages_page.json",
        must_have=(
            "body.object",
            "body.items",
            "body.cursor",
            "body.items[].object",
            "body.items[].id",
            "body.items[].chat_id",
            "body.items[].timestamp",
            "body.items[].is_sender",
            "body.items[].message_type",
        ),
        # `message_type` is documented on Message but is not in its required
        # list -- the engine's inbound/echo classifier reads it regardless.
        inferred_paths=("body.items[].message_type",),
        question=None,
    ),
    Expectation(
        key="webhooks",
        inferred="",  # WPU3's webhook fixtures are payloads, not this list shape.
        real="webhooks_list.json",
        must_have=("body.object", "body.items", "body.cursor"),
        # Per-item shape is deliberately unchecked: this row exists to pin the
        # REGISTRATION list (the nearest real v1 route to the v2-only
        # `/webhooks/conversations/` delivery log this plan used to carry --
        # see `http.route_webhooks_list`), and an org with zero webhooks
        # registered answers with an empty `items`, which says nothing about
        # item fields either way.
        question=None,
    ),
    Expectation(
        key="rate_limits",
        inferred="",  # no inferred counterpart — nothing was ever invented here.
        real="",  # no single dedicated fixture — see the class docstring.
        must_have=(),
        question="Q10",
    ),
)

# Closed vocabularies Unipile's v1 reference declares as an enum for a
# specific must_have path, keyed by (Expectation.key, path). A real string
# value outside the set is a `vocabulary` blocker (the severity rule below),
# independent of and checked before the generic type comparison.
#
# Every `body.object` entry is the response's own type name: encoding them
# here is what makes "did we get the v1 shape or something else" a mechanical
# check rather than a reading of the diff list.
CLOSED_VOCAB: dict[tuple[str, str], frozenset[str]] = {
    ("accounts_list", "body.object"): frozenset({"AccountList"}),
    ("account_get", "body.object"): frozenset({"Account"}),
    # Account.sources[].status -- this is where a v1 account actually carries
    # its status (there is no top-level `status` field; the v2-era expectation
    # that there was is exactly what run 23 disproved).
    ("account_get", "body.sources[].status"): frozenset(
        {"OK", "STOPPED", "ERROR", "CREDENTIALS", "PERMISSIONS", "CONNECTING"}
    ),
    ("account_get", "body.type"): frozenset(
        {"MOBILE", "MAIL", "GOOGLE_OAUTH", "ICLOUD", "OUTLOOK", "GOOGLE_CALENDAR",
         "WHATSAPP", "LINKEDIN", "SLACK", "TWITTER", "EXCHANGE", "TELEGRAM"}
    ),
    ("profile", "body.object"): frozenset({"UserProfile"}),
    ("profile", "body.network_distance"): frozenset(
        {"FIRST_DEGREE", "SECOND_DEGREE", "THIRD_DEGREE", "OUT_OF_NETWORK"}
    ),
    ("relations", "body.object"): frozenset({"UserRelationsList"}),
    ("relations", "body.items[].object"): frozenset({"UserRelation"}),
    ("invites_sent", "body.object"): frozenset({"InvitationList"}),
    ("invites_sent", "body.items[].object"): frozenset({"InvitationSent"}),
    ("invite_ok", "body.object"): frozenset({"UserInvitationSent"}),
    ("start_chat", "body.object"): frozenset({"ChatStarted"}),
    ("send_message", "body.object"): frozenset({"MessageSent"}),
    ("chats", "body.object"): frozenset({"ChatList"}),
    ("chats", "body.items[].object"): frozenset({"Chat"}),
    ("chat_messages", "body.object"): frozenset({"MessageList"}),
    ("chat_messages", "body.items[].object"): frozenset({"Message"}),
    # Message.message_type -- v1 carries three values the v2-era set never had
    # (STORY_MENTION, STORY_REPLY, CONTACT). null is allowed by the type and is
    # never a vocabulary violation -- see `diff_fixture`, which only checks
    # strings.
    ("chat_messages", "body.items[].message_type"): frozenset(
        {"MESSAGE", "INVITATION", "INMAIL", "INMAIL_REPLY", "INMAIL_DECLINE",
         "INMAIL_ACCEPT", "STORY_MENTION", "STORY_REPLY", "CONTACT"}
    ),
    ("webhooks", "body.object"): frozenset({"WebhookList"}),
}


# ---------------------------------------------------------------------------
# paths_of — the one flattener every comparison in this file is built on.
# ---------------------------------------------------------------------------


def paths_of(value: object, prefix: str = "") -> dict[str, str]:
    """Dotted path -> Python type name, for every path reachable in `value`.

    - A dict key starting with `"_"` is skipped entirely, at any depth —
      this is simultaneously the generic recursion rule and the whole
      envelope-provenance rule (see the module docstring): a fixture
      envelope's only non-underscore top-level keys are `status`, `headers`
      and `body`, so calling `paths_of` on a whole envelope naturally
      yields `"status"`, `"headers.*"` and `"body.*"` paths with no
      envelope-specific code anywhere in this function.
    - A dict or a list is recorded at its OWN path with the container's
      type name (`"dict"` / `"list"`) as well as being recursed into, so a
      `must_have` path that names a whole object (e.g.
      `"body.metadata.products_connection_status"`, typed `unknown` in
      `convex/unipile.ts`) or a whole array (e.g. `"body.items"`) can be
      checked for presence without needing one of its children to exist.
    - Every list index collapses to `"[]"`, so a 1-item page and a 20-item
      page of the same shape produce identical path sets. When list items
      are NOT uniformly shaped (an optional field present on some items,
      absent or a different type on others), later items silently
      overwrite earlier ones at the same collapsed path — an accepted
      limitation of a `dict[str, str]` return type, and harmless for every
      `must_have` path in `EXPECTATIONS`, none of which name a field that
      varies in type across items in a real fixture.
    - The root call should be given `prefix=""`: the root value itself
      (typically a whole envelope dict) is never recorded as a path, only
      recursed into.
    """
    result: dict[str, str] = {}
    if isinstance(value, dict):
        if prefix:
            result[prefix] = "dict"
        for key, child in value.items():
            if isinstance(key, str) and key.startswith("_"):
                continue
            child_prefix = f"{prefix}.{key}" if prefix else str(key)
            result.update(paths_of(child, child_prefix))
    elif isinstance(value, list):
        if prefix:
            result[prefix] = "list"
        child_prefix = f"{prefix}[]" if prefix else "[]"
        for item in value:
            result.update(paths_of(item, child_prefix))
    else:
        if prefix:
            result[prefix] = type(value).__name__
    return result


def _walk_values(value: object, segments: list[str]) -> Iterator[object]:
    """Yield every value reachable at a `paths_of`-style dotted path,
    expanding a `"key[]"` segment across every item of that list. Used only
    for the closed-vocabulary check, where the ACTUAL value (not just its
    type name) has to be inspected."""
    if not segments:
        yield value
        return
    segment, rest = segments[0], segments[1:]
    if segment.endswith("[]"):
        key = segment[:-2]
        if not isinstance(value, dict) or not isinstance(value.get(key), list):
            return
        for item in value[key]:
            yield from _walk_values(item, rest)
    else:
        if not isinstance(value, dict) or segment not in value:
            return
        yield from _walk_values(value[segment], rest)


def _values_at(envelope: dict, path: str) -> list[object]:
    return list(_walk_values(envelope, path.split(".")))


def _list_at(envelope: dict, path: str) -> list | None:
    """The actual list value at a plain (no `[]`) dotted path, or `None`
    when nothing lives there or what lives there isn't a list. Used
    wherever a caller needs to tell "the list is absent" apart from "the
    list is present but has zero items" -- a distinction `paths_of` cannot
    make, since it collapses every list to the type name `"list"` with no
    record of how many items it actually had."""
    values = _values_at(envelope, path)
    if len(values) == 1 and isinstance(values[0], list):
        return values[0]
    return None


def _enclosing_list_is_empty(real: dict, path: str) -> bool:
    """True when `path` is a per-item field (contains a `"[]"` segment,
    e.g. `"body.items[].id"`) whose immediate enclosing list IS present in
    `real` but has zero items. That is the one case where `paths_of` never
    emitting a child path for `path` means "there was nothing on this page
    to check", not "the field is missing" -- see `diff_fixture`'s review
    fix, 2026-09-18 ("an empty items page is read as positive evidence
    that fields are absent"). A path with no `"[]"` segment, or one whose
    enclosing list is absent entirely (not merely empty), returns `False`
    -- the ordinary `missing`/`blocker` rule still applies to those; a list
    key that never comes back on the real response AT ALL is still real,
    reportable evidence, not something to soften into "inconclusive".
    """
    segments = path.split(".")
    for i, segment in enumerate(segments):
        if segment.endswith("[]"):
            container_path = ".".join(segments[:i] + [segment[:-2]])
            container = _list_at(real, container_path)
            return container is not None and len(container) == 0
    return False


# ---------------------------------------------------------------------------
# Diff — one disagreement between an inferred fixture and its real
# counterpart, or between a real body and what the engine requires of it.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Diff:
    key: str
    kind: str  # "missing" | "extra" | "type" | "status" | "envelope" | "vocabulary"
    path: str
    inferred: str
    real: str
    severity: str  # "blocker" | "major" | "minor" | "informational"
    action: str
    # "reference" (the default): this path's expectation comes from
    # Unipile's own v1 reference page, which marks it required. "inferred":
    # the reference leaves it open (documented-but-optional, undocumented
    # but observed live, or a shape declared as provider-specific), so the
    # expectation is OUR reading and the live run is what settles it. The
    # differ stamps this per Diff off `Expectation.inferred_paths`.
    basis: str = "reference"

    def to_dict(self) -> dict:
        return asdict(self)


# `kind="envelope"` is part of the closed vocabulary above but is never
# produced mechanically by `diff_fixture` — it is reserved for a
# hand-authored `Diff` a caller adds when a whole response's SHAPE changed
# in a way no single dotted path captures (WPU3b's own "part A" run report
# has an example: the `items`/`cursor` vs `data`/`next_cursor` page-envelope
# finding, which is a statement about every list route at once, not one
# path on one fixture). `diff_fixture` only ever emits `missing`, `type`,
# `status`, `vocabulary` and `extra`.


def _action_for_missing(exp: Expectation, path: str) -> str:
    return (
        f"{exp.key}: the real body never sends `{path}`, which the engine reads unconditionally — "
        "WPU4/WPU5/WPU9 must handle its absence explicitly (a default, a guard, or a malformed-body "
        "path) rather than assuming presence the way the inferred fixture did."
    )


def _action_for_missing_inferred(exp: Expectation, path: str) -> str:
    return (
        f"{exp.key}: the real body never sends `{path}`, and Unipile's v1 reference never "
        "promised it either -- this path was OUR inference (documented-but-optional, "
        "undocumented-but-seen-live, or inside a provider-specific shape), so its absence "
        "corrects the inference rather than breaking a documented contract. The engine still "
        "reads it: WPU4/WPU5/WPU9 need a guard or a default, but this is not evidence Unipile "
        "changed anything."
    )


def _action_for_missing_inconclusive(exp: Expectation, path: str) -> str:
    return (
        f"{exp.key}: `{path}` could not be checked -- the one real page pinned this run has ZERO "
        "items, so there is nothing on it to inspect. This is NOT evidence the field is absent: an "
        "empty or final page commonly omits per-item detail even on a route that carries it "
        "elsewhere. Pin a real page with at least one item before treating this path's presence "
        "either way as settled."
    )


def _action_for_type(exp: Expectation, path: str, inferred_type: str, real_type: str) -> str:
    return (
        f"{exp.key}: `{path}` is a {real_type} on the real response but the inferred fixture (and any "
        f"code checked against it) assumed a {inferred_type} — WPU4/WPU5/WPU9 must fix the read before "
        "this field is trusted."
    )


def _action_for_status(exp: Expectation, inferred_status: object, real_status: object) -> str:
    return (
        f"{exp.key}: the real call answered HTTP {real_status} where the inferred fixture assumed "
        f"{inferred_status} — WPU4/WPU5/WPU9's disposition table must be checked against the real "
        "status before this call's error handling is trusted."
    )


def _action_for_vocabulary(exp: Expectation, path: str, allowed: str, real_value: str) -> str:
    return (
        f"{exp.key}: `{path}` came back {real_value!r}, outside the closed union ({allowed}) "
        "`convex/unipile.ts` declares — WPU4/WPU5/WPU9 must add it to the union or translate it "
        "before this field is trusted."
    )


def _action_for_extra_minor(exp: Expectation, path: str) -> str:
    return (
        f"{exp.key}: the inferred fixture assumed `{path}` but the real body omits it — not read by "
        "the engine today, but WPU3's fixture should stop asserting a shape reality does not have."
    )


def _action_for_extra_informational(exp: Expectation, path: str, real_type: str) -> str:
    return (
        f"{exp.key}: the real body carries `{path}` ({real_type}), which WPU3 never modeled — nothing "
        "reads it today; worth a look for WPU4/WPU5/WPU9 in case it is useful evidence."
    )


def diff_fixture(exp: Expectation, inferred: dict | None, real: dict) -> list[Diff]:
    """Every disagreement between one real fixture and its inferred
    counterpart (or, when `inferred` is `None`, every `must_have` path the
    real body fails to satisfy on its own).

    The severity rule (PRD §10.2 WPU3b, this unit's instructions) is
    mechanical, applied in this order:

    1. a `must_have` path absent from the real body -> blocker, `missing`
       -- UNLESS it is one of `exp.inferred_paths`, in which case it is
       `major`, `missing`, `basis="inferred"`: Unipile's v1 reference never
       promised that field, so reality omitting it corrects OUR reading
       rather than breaking a documented contract (the engine still reads
       it, so it is still reported, just not as a contract violation).
       Also UNLESS the path is a per-item field (`"...[].field"`) whose
       enclosing list is present but has ZERO items on the one real page
       pinned this run, in which case there is nothing to check either way
       and it is `informational`, `missing` instead (review fix, 2026-09-18,
       "an empty items page is read as positive evidence that fields are
       absent" -- see `_enclosing_list_is_empty`). A `must_have` path whose
       enclosing list is absent ENTIRELY (never returned at all, not merely
       empty) still gets the ordinary blocker: that is real, reportable
       evidence about the route's shape, not an inconclusive page.
    2. a `must_have` path whose real value sits outside a closed vocabulary
       -> blocker, `vocabulary` (checked BEFORE the generic type comparison,
       since a vocabulary violation is a str/str type match that would
       otherwise pass rule 3 silently)
    3. a `must_have` path present with a different type than inferred ->
       blocker, `type`
    4. a differing HTTP status between inferred and real -> major, `status`
    5. a path present in inferred but not `must_have`, absent from real ->
       minor, `extra`
    6. a path present only in the real body, not in inferred at all ->
       informational, `extra`

    Rules 4 to 6 need an inferred fixture to compare against; when
    `inferred is None` (no fixture was ever invented for this call) only
    rules 1 to 3 apply, over the real body alone.
    """
    diffs: list[Diff] = []
    real_paths = paths_of(real)
    inferred_paths = paths_of(inferred) if inferred is not None else {}
    # Paths whose EXPECTATION is ours rather than Unipile's reference (see
    # `Expectation.inferred_paths`). Every Diff on one of them is stamped
    # `basis="inferred"`, and a plain absence is reported `major` instead of
    # `blocker` -- the reference never promised the field, so reality not
    # sending it corrects our reading rather than violating a contract.
    ours = set(exp.inferred_paths)

    def _basis(path: str) -> str:
        return "inferred" if path in ours else "reference"

    if inferred is not None:
        inferred_status = inferred.get("status")
        real_status = real.get("status")
        if inferred_status != real_status:
            diffs.append(
                Diff(
                    key=exp.key,
                    kind="status",
                    path="status",
                    inferred=str(inferred_status),
                    real=str(real_status),
                    severity="major",
                    action=_action_for_status(exp, inferred_status, real_status),
                    basis="reference",
                )
            )

    for path in exp.must_have:
        real_type = real_paths.get(path)
        if real_type is None:
            if "[]" in path and _enclosing_list_is_empty(real, path):
                diffs.append(
                    Diff(
                        key=exp.key,
                        kind="missing",
                        path=path,
                        inferred=inferred_paths.get(path, "n/a"),
                        real="unknown (page has zero items)",
                        severity="informational",
                        action=_action_for_missing_inconclusive(exp, path),
                        basis=_basis(path),
                    )
                )
                continue
            is_ours = path in ours
            diffs.append(
                Diff(
                    key=exp.key,
                    kind="missing",
                    path=path,
                    inferred=inferred_paths.get(path, "n/a"),
                    real="absent",
                    severity="major" if is_ours else "blocker",
                    action=(_action_for_missing_inferred(exp, path) if is_ours
                            else _action_for_missing(exp, path)),
                    basis=_basis(path),
                )
            )
            continue

        vocab = CLOSED_VOCAB.get((exp.key, path))
        if vocab is not None:
            offenders = [v for v in _values_at(real, path) if isinstance(v, str) and v not in vocab]
            if offenders:
                diffs.append(
                    Diff(
                        key=exp.key,
                        kind="vocabulary",
                        path=path,
                        inferred="|".join(sorted(vocab)),
                        real=offenders[0],
                        severity="blocker",
                        action=_action_for_vocabulary(
                            exp, path, "|".join(sorted(vocab)), offenders[0]
                        ),
                        basis=_basis(path),
                    )
                )
                continue

        if inferred is not None:
            inferred_type = inferred_paths.get(path)
            if inferred_type is not None and inferred_type != real_type:
                diffs.append(
                    Diff(
                        key=exp.key,
                        kind="type",
                        path=path,
                        inferred=inferred_type,
                        real=real_type,
                        severity="blocker",
                        action=_action_for_type(exp, path, inferred_type, real_type),
                        basis=_basis(path),
                    )
                )

    if inferred is not None:
        for path, inferred_type in inferred_paths.items():
            if path in exp.must_have:
                continue
            if path not in real_paths:
                diffs.append(
                    Diff(
                        key=exp.key,
                        kind="extra",
                        path=path,
                        inferred=inferred_type,
                        real="absent",
                        severity="minor",
                        action=_action_for_extra_minor(exp, path),
                        basis="reference",
                    )
                )
        for path, real_type in real_paths.items():
            if path not in inferred_paths:
                diffs.append(
                    Diff(
                        key=exp.key,
                        kind="extra",
                        path=path,
                        inferred="absent",
                        real=real_type,
                        severity="informational",
                        action=_action_for_extra_informational(exp, path, real_type),
                        basis="reference",
                    )
                )

    return diffs


# ---------------------------------------------------------------------------
# run_taxonomy — every Expectation, diffed.
# ---------------------------------------------------------------------------


def _load_inferred(exp: Expectation) -> dict | None:
    """The invented fixture for one Expectation, or `None` when there is
    none to load (an empty `inferred` name, a file that no longer exists,
    or a file that fails to parse). Never raises: a missing or broken
    inferred fixture degrades the comparison to `must_have`-only, it does
    not stop the run."""
    if not exp.inferred:
        return None
    try:
        return json.loads((INFERRED_DIR / exp.inferred).read_text())
    except (OSError, json.JSONDecodeError):
        return None


def run_taxonomy(present: dict[str, dict]) -> tuple[list[Diff], list[str]]:
    """Diff every `Expectation` that has a real fixture in `present` against
    its inferred counterpart (loaded from `INFERRED_DIR`).

    `present` maps `Expectation.key` -> the loaded real fixture envelope —
    supplied entirely by the caller; this function never touches `REAL_DIR`
    itself. An `Expectation` whose `key` is absent from `present` is
    recorded in `missing_keys` rather than compared against a stand-in — the
    caller (the probe's CLI) is the one that turns a missing key into a
    `probe:no_real_fixture` stop, never a guess dressed as a comparison.

    An `Expectation` with `real == ""` (today, only `rate_limits`: "vs
    headers of any live response", no single dedicated file) has no
    single-fixture check to run at all and is skipped here entirely — it is
    never diffed and never counted missing. `answers()` derives its
    question directly from whatever real fixtures happen to be in
    `present`.
    """
    diffs: list[Diff] = []
    missing_keys: list[str] = []
    for exp in EXPECTATIONS:
        if not exp.real:
            continue
        real = present.get(exp.key)
        if real is None:
            missing_keys.append(exp.key)
            continue
        diffs.extend(diff_fixture(exp, _load_inferred(exp), real))
    return diffs, missing_keys


# ---------------------------------------------------------------------------
# answers — Q5, Q7, Q10, Q14, each one plain sentence, never a guess.
# ---------------------------------------------------------------------------

_BY_KEY: dict[str, Expectation] = {exp.key: exp for exp in EXPECTATIONS}


def _fixture_cite(exp: Expectation) -> str:
    return str(REAL_DIR / exp.real)


def _answer_q5(present: dict[str, dict]) -> str:
    exp = _BY_KEY["invite_ok"]
    real = present.get("invite_ok")
    if real is None:
        return (
            "still open: no real invite response has been pinned yet — WPU3b's seat-dependent "
            "writes have not run against Mahan's throwaway seat."
        )
    usage_values = _values_at(real, "body.usage")
    if usage_values:
        return (
            f"Yes on this one send — the invite response carries usage={usage_values[0]!r}, a "
            f"first-party quota signal (evidenced by {_fixture_cite(exp)}). Log more sends before "
            "trusting it as the governor's primary signal (note 03 recommends looking again after 20)."
        )
    return (
        f"still open: {_fixture_cite(exp)} carried no `usage` field on this one send. Unipile "
        "documents the field firing only at the 50/75/90/95 landings, so one absence does not settle "
        "whether it ever populates for LinkedIn — more sends are needed, not a guess."
    )


def _answer_q7(present: dict[str, dict]) -> str:
    exp = _BY_KEY["invites_sent"]
    real = present.get("invites_sent")
    if real is None:
        return (
            "still open: no real sent-invitations page has been pinned yet. Unipile's v1 "
            "reference for GET /api/v1/users/invite/sent DOES document a `cursor` on the "
            "InvitationList response and a `cursor` query param, so the paper answer is yes — "
            "but the page has to be seen to be believed, and it has not been seen yet."
        )
    real_paths = paths_of(real)
    cursor_type = real_paths.get("body.cursor")
    if cursor_type is not None:
        return (
            f"Yes — the real sent-invitations page carries a `cursor` field ({cursor_type}), so a "
            f"steady-state pending count above the page limit will not go blind (evidenced by "
            f"{_fixture_cite(exp)})."
        )
    # Review fix, 2026-09-18 ("an empty items page is read as positive
    # evidence that fields are absent"): a page with zero items is, by
    # definition, either the FIRST page of an empty list or the LAST page
    # of a paginated one -- and a cursor is routinely omitted specifically
    # on a final/empty page even on a route that supports one elsewhere.
    # Concluding "No, this route never paginates" from that one shape is an
    # overreach independent of the emptiness issue `diff_fixture` fixes
    # separately: a POPULATED page (at least one item) that still carries
    # no cursor key is real, confident evidence; an EMPTY one is not.
    items = _list_at(real, "body.items")
    if items == []:
        return (
            "still open: the one real sent-invitations page pinned this run has zero items and no "
            "`cursor` field either — an empty/final page commonly omits `cursor` even on a route "
            f"that supports it elsewhere, so this single observation cannot settle the question "
            f"either way (evidenced by {_fixture_cite(exp)}); a page with at least one item, or a "
            "second page fetched with an offset, is needed before concluding either way."
        )
    return (
        f"No — the real sent-invitations page carries item(s) but no `cursor` field at all, "
        f"CONTRADICTING the v1 reference, which documents one on InvitationList; a pending count "
        f"at the page limit would go blind with no signal of overflow (evidenced by "
        f"{_fixture_cite(exp)})."
    )


def _answer_q10(present: dict[str, dict]) -> str:
    found: list[tuple[str, str, object]] = []
    for key, fixture in present.items():
        headers = fixture.get("headers") if isinstance(fixture, dict) else None
        if not isinstance(headers, dict):
            continue
        for name, value in headers.items():
            lowered = name.lower()
            if lowered.startswith("x-ratelimit") or lowered == "retry-after":
                found.append((key, name, value))
    if found:
        cited = "; ".join(f"{key}: {name}={value!r}" for key, name, value in found)
        return f"Yes — real rate-limit headers were observed: {cited}."
    return (
        "still open: no pinned real response carried an `x-ratelimit-*` or `retry-after` header. "
        "Unipile publishes zero concrete numbers and points at the dashboard's Rate Limits page, "
        "which is a human step this module cannot take — stays open until a header appears or a "
        "human records the dashboard's numbers."
    )


def _answer_q14(present: dict[str, dict]) -> str:
    """Where `member_urn` actually lives on v1.

    The v1 reference splits the two surfaces: `UserRelation` (a relations
    page item) lists `member_urn` among its REQUIRED fields, while the
    LinkedIn `UserProfile` returned by `GET /users/{identifier}` has no
    `member_urn` field at all. Both halves are checked against the real
    fixture anyway rather than answered from the reference, because that is
    the whole point of pinning one. Note the v1 paths: a relations item is
    FLAT (`body.items[].member_urn`), not nested under a `user` object the
    way the v2 shape was.
    """
    notes: list[str] = []

    profile_exp = _BY_KEY["profile"]
    profile_real = present.get("profile")
    if profile_real is not None:
        present_on_profile = "body.member_urn" in paths_of(profile_real)
        notes.append(
            f"{'present' if present_on_profile else 'absent'} on the v1 profile response "
            f"(evidenced by {_fixture_cite(profile_exp)})"
        )

    relations_exp = _BY_KEY["relations"]
    relations_real = present.get("relations")
    if relations_real is not None:
        # Review fix, 2026-09-18 ("an empty items page is read as positive
        # evidence that fields are absent"): zero items means there is
        # nothing to check `member_urn` against, one way or the other --
        # "absent" would be a false negative dressed as evidence.
        if _list_at(relations_real, "body.items") == []:
            notes.append(
                f"inconclusive on v1 relation items — the one real relations page pinned this run "
                f"has zero items, nothing to check per-item field presence against "
                f"(evidenced by {_fixture_cite(relations_exp)})"
            )
        else:
            present_on_relation = "body.items[].member_urn" in paths_of(relations_real)
            notes.append(
                f"{'present' if present_on_relation else 'absent'} on v1 relation items "
                f"(evidenced by {_fixture_cite(relations_exp)})"
            )

    if not notes:
        return (
            "still open: neither a real profile fetch nor a real relations page has been pinned "
            "yet — the v1 reference lists member_urn as required on UserRelation and carries no "
            "such field on UserProfile, but neither has been observed live."
        )
    return "member_urn is " + "; and ".join(notes) + "."


def answers(diffs: list[Diff], present: dict[str, dict]) -> dict[str, str]:
    """Q5, Q7, Q10 and Q14 (PRD §11.2), each one plain sentence ending with
    the real fixture that evidences it when one exists. `diffs` is accepted
    for symmetry with `run_taxonomy`'s output and so a future question can
    be answered from a specific `Diff` rather than re-deriving it from
    `present`; today every answer is derived directly from `present`, since
    none of Q5/Q7/Q10/Q14 is itself a `must_have` blocker question — they
    ask what the shape IS, not whether it matches an assumption."""
    del diffs  # reserved for a future question that reads a specific Diff; unused today.
    return {
        "Q5": _answer_q5(present),
        "Q7": _answer_q7(present),
        "Q10": _answer_q10(present),
        "Q14": _answer_q14(present),
    }


# ---------------------------------------------------------------------------
# CLI — reads REAL_DIR (and, through run_taxonomy, INFERRED_DIR), writes
# nothing, makes no network call. Prints one JSON report to stdout for a
# human or a calling script (`contract.py`) to read; this module never
# writes the run report or the PRD itself.
# ---------------------------------------------------------------------------


def _load_present() -> dict[str, dict]:
    present: dict[str, dict] = {}
    for exp in EXPECTATIONS:
        if not exp.real:
            continue
        try:
            present[exp.key] = json.loads((REAL_DIR / exp.real).read_text())
        except (OSError, json.JSONDecodeError):
            continue
    return present


def main() -> int:
    present = _load_present()
    diffs, missing_keys = run_taxonomy(present)
    report = {
        "present_keys": sorted(present),
        "missing_keys": missing_keys,
        "diffs": [d.to_dict() for d in diffs],
        "answers": answers(diffs, present),
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
