/// <reference types="vite/client" />

// Round two F3's regression suite for the two-field error taxonomy
// (context/process/12-linkedin-engine-prd.md §5.5, §5.6; WPU3 unit
// "errors.ts, the two-field taxonomy"; RE-CHECKED WPU3c, unit "errors.ts
// re-checked against the v1 reference"). No network: every classification
// here runs on plain objects, either loaded from the fixture table below or
// synthesised straight from `UNIPILE_TYPE_TABLE`/`UNIPILE_NETWORK_TABLE`.
//
// This file owns nothing under tools/linkedin/fixtures/unipile/ or
// convex/fakeUnipile.ts — those are sibling WPU3/WPU3c units (U1 built
// `fixtures/unipile/fake/` and `fakeUnipile.ts`'s `FIXTURE_OWNERSHIP`). The
// last test imports `FIXTURE_OWNERSHIP` from `./fakeUnipile` to prove this
// file references every fixture it is assigned there.
//
// `fixtures/unipile/fake/README.md` and several of U1's fixture `_note`
// fields flag, as an "OPEN ISSUE", that several real-shaped v1 fixtures
// (`auth_invalid_credentials`, `rate_limit_too_many_requests`,
// `api_500_unexpected_error`, `invite_422_unprocessable_generic`) fell
// through to `UNKNOWN_TYPE_ROW` against the errors.ts U1 built against.
// **That issue is fixed by this pass**: `errors.ts`'s WPU3c provenance pass
// adds the exact `errors/*` aliases those fixtures need
// (`errors/invalid_credentials`, `errors/too_many_requests`,
// `errors/unexpected_error`, `errors/unprocessable_entity`), each pointing
// at the SAME `TypeRow` object as the inferred row it mirrors. The tests
// below assert the FIXED behaviour, not the open issue.
import { describe, expect, test } from "vitest";
import {
  CERTAINLY_NOT_DELIVERED_CODES,
  INFERRED_ONLY_TYPES,
  LEDGER_REASONS,
  PRE_CONNECT_ERROR_PATTERNS,
  PROVIDER_RATE_LIMIT_HALT_THRESHOLD,
  READ_CATEGORIES,
  RETRY_ONCE_CODES,
  UNIPILE_NETWORK_TABLE,
  UNIPILE_TYPE_TABLE,
  V1_DOCUMENTED_TYPES,
  WRITE_CATEGORIES,
  classifyClaimNeverSent,
  classifyNetworkError,
  classifyResponse,
  escalateProviderRateLimit,
  isIndeterminateSend,
  type CallCategory,
  type UnipileClassification,
  type UnipileErrorCode,
} from "./errors";
// fakeUnipile.ts is a sibling WPU3/WPU3c unit's file (FakeUnipile, the
// response table). This file touches nothing in it except
// FIXTURE_OWNERSHIP, read for the last test's coverage check.
import { FIXTURE_OWNERSHIP } from "./fakeUnipile";
// The real closed list (reasons.py's mirror) — the direct fix for the review
// finding that the old "no silent bucket" test only checked membership in
// errors.ts's OWN LEDGER_REASONS, which proved nothing. errors.ts itself may
// not import this module (its own "imports nothing" rule), but a test file is
// not bound by that, and this is exactly the cross-check LEDGER_REASONS's own
// doc comment calls for.
import { RECORD_STOPS, SEND_STOPS, SEQUENCE_STOPS } from "./reasons";

const REAL_CLOSED_REASONS: ReadonlySet<string> = new Set<string>([
  ...SEND_STOPS,
  ...RECORD_STOPS,
  ...SEQUENCE_STOPS,
]);

// ---------------------------------------------------------------------------
// Fixture loading
// ---------------------------------------------------------------------------

type FixtureFile = {
  status: number;
  headers?: Record<string, string>;
  body: unknown;
  _source?: string;
};

// WPU3c re-cut: fixtures now live under fixtures/unipile/fake/ (U1's v1
// corpus), not flat under fixtures/unipile/. NOTE the path is
// `../fixtures/...`, ONE LEVEL, not the `../../fixtures/...` the PRD scope
// text writes: this test file lives at tools/linkedin/convex/, so `../..`
// would resolve to tools/ and the glob would silently return {}.
const FIXTURES = import.meta.glob("../fixtures/unipile/fake/*.json", {
  eager: true,
  import: "default",
}) as Record<string, FixtureFile>;

function basename(path: string): string {
  const file = path.split("/").pop() ?? path;
  return file.replace(/\.json$/, "");
}

const FIXTURES_BY_NAME: Record<string, FixtureFile> = Object.fromEntries(
  Object.entries(FIXTURES).map(([path, file]) => [basename(path), file]),
);

const ALL_CATEGORIES: readonly CallCategory[] = [
  ...READ_CATEGORIES,
  ...WRITE_CATEGORIES,
];

// Tracks which fixtures a named test actually read, for the ownership-
// coverage test at the bottom — the same shape the ledger law wants: every
// row accounted for, not just a count.
const touchedFixtures = new Set<string>();

function readFixture(name: string): FixtureFile {
  const file = FIXTURES_BY_NAME[name];
  if (!file) {
    throw new Error(`fixture "${name}" not found under ../fixtures/unipile/fake/ (have: ${Object.keys(FIXTURES_BY_NAME).join(", ")})`);
  }
  touchedFixtures.add(name);
  return file;
}

function classifyFixture(name: string, category: CallCategory): UnipileClassification {
  const f = readFixture(name);
  return classifyResponse({ status: f.status, body: f.body, bodyRead: true, headers: f.headers, category });
}

// ---------------------------------------------------------------------------
// 1. The fixture glob actually loaded something — a mis-typed path must
//    fail loudly, never silently return {}. The exact total is the union of
//    this file's fixtures and unipile.test.ts's (a sibling unit's file),
//    owned by `fakeUnipile.ts`'s `FIXTURE_OWNERSHIP` — the coverage test at
//    the bottom asserts the exact match against that authority.
// ---------------------------------------------------------------------------

test("the fixture glob under fixtures/unipile/fake/ loads at least one file", () => {
  expect(Object.keys(FIXTURES).length).toBeGreaterThan(0);
});

// A prior version of this list invented ten of its fourteen strings — none of
// them existed in reasons.py, and this file's own "no silent bucket" test
// (below) only ever checked membership in LEDGER_REASONS itself, so the
// mismatch was invisible to the suite (round-one review finding). Fixed:
// LEDGER_REASONS is now exactly the eight real reasons.py strings
// errors.ts's terminal (non-retry_once) classifications actually cite, and
// every one of them is verified against the real closed list, not against
// itself. The WPU3c provenance pass adds no new reason string (every v1
// alias reuses an existing row's already-verified reason), so this count is
// unchanged from WPU3.
test("LEDGER_REASONS is exactly eight strings, no more, no fewer, and every one is a real reasons.py reason", () => {
  expect(LEDGER_REASONS.length).toBe(8);
  expect(new Set(LEDGER_REASONS).size).toBe(8);
  for (const reason of LEDGER_REASONS) {
    expect(REAL_CLOSED_REASONS, `"${reason}" must be a real reasons.py/reasons.ts reason`).toContain(reason);
  }
});

// ---------------------------------------------------------------------------
// 2. V1_DOCUMENTED_TYPES and INFERRED_ONLY_TYPES partition the table exactly
//    (WPU3c step 1's machine-readable answer to "mark the ones only
//    inferred").
// ---------------------------------------------------------------------------

describe("V1_DOCUMENTED_TYPES and INFERRED_ONLY_TYPES partition UNIPILE_TYPE_TABLE exactly", () => {
  test("the two lists are disjoint and their union is exactly Object.keys(UNIPILE_TYPE_TABLE)", () => {
    const v1 = new Set(V1_DOCUMENTED_TYPES);
    const inferred = new Set(INFERRED_ONLY_TYPES);
    expect(v1.size).toBe(V1_DOCUMENTED_TYPES.length);
    expect(inferred.size).toBe(INFERRED_ONLY_TYPES.length);

    const overlap = V1_DOCUMENTED_TYPES.filter((k) => inferred.has(k));
    expect(overlap, "a key cannot be both v1-documented and inferred-only").toEqual([]);

    const union = new Set([...v1, ...inferred]);
    const tableKeys = new Set(Object.keys(UNIPILE_TYPE_TABLE));
    expect(union).toEqual(tableKeys);
  });

  test("every INFERRED_ONLY_TYPES key starts api/ or provider/ — no errors/* key is left unbacked by the v1 reference", () => {
    for (const key of INFERRED_ONLY_TYPES) {
      expect(key.startsWith("api/") || key.startsWith("provider/"), `"${key}" must start api/ or provider/`).toBe(true);
    }
  });

  test("every V1_DOCUMENTED_TYPES key starts errors/ — Unipile's v1 reference documents ONLY that prefix", () => {
    for (const key of V1_DOCUMENTED_TYPES) {
      expect(key.startsWith("errors/"), `"${key}" must start errors/`).toBe(true);
    }
  });

  test("both lists are sorted, one per line, as the spec requires", () => {
    expect([...V1_DOCUMENTED_TYPES]).toEqual([...V1_DOCUMENTED_TYPES].sort());
    expect([...INFERRED_ONLY_TYPES]).toEqual([...INFERRED_ONLY_TYPES].sort());
  });
});

// ---------------------------------------------------------------------------
// 3. Every v1 alias resolves to the SAME classification object identity as
//    the row it mirrors (catches a drifted copy-paste) — WPU3c step 2, the
//    actual wire-correctness fix.
// ---------------------------------------------------------------------------

test("every v1 alias is the SAME TypeRow object as the inferred row it mirrors, never a copy", () => {
  const aliasPairs: ReadonlyArray<readonly [string, string]> = [
    ["errors/invalid_parameters", "api/invalid_parameters"],
    ["errors/malformed_request", "api/invalid_parameters"],
    ["errors/missing_parameters", "api/invalid_parameters"],
    ["errors/content_too_large", "api/invalid_parameters"],
    ["errors/invalid_url", "api/invalid_parameters"],
    ["errors/unescaped_characters", "api/invalid_parameters"],
    ["errors/limit_too_high", "api/invalid_parameters"],
    ["errors/unsupported_media_type", "api/invalid_parameters"],
    ["errors/invalid_resource_identifier", "api/resource_not_found"],
    ["errors/missing_credentials", "api/missing_authorization"],
    ["errors/invalid_credentials", "provider/invalid_credentials"],
    ["errors/expired_credentials", "api/expired_authorization"],
    ["errors/invalid_proxy_credentials", "api/proxy_auth_error"],
    ["errors/disconnected_account", "provider/invalid_authorization"],
    ["errors/disconnected_feature", "provider/invalid_authorization"],
    ["errors/wrong_account", "provider/invalid_authorization"],
    ["errors/multiple_sessions", "provider/invalid_authorization"],
    ["errors/expired_link", "provider/invalid_authorization"],
    ["errors/insufficient_privileges", "provider/insufficient_permissions"],
    ["errors/insufficient_permissions", "provider/insufficient_permissions"],
    ["errors/account_mismatch", "provider/account_mismatch"],
    ["errors/session_mismatch", "provider/account_mismatch"],
    ["errors/feature_not_subscribed", "api/inactive_subscription"],
    ["errors/subscription_required", "api/inactive_subscription"],
    ["errors/unknown_authentication_context", "provider/unknown_authentication_context"],
    ["errors/action_required", "provider/unknown_authentication_context"],
    ["errors/unprocessable_entity", "provider/unprocessable_entity"],
    ["errors/payment_error", "provider/unprocessable_entity"],
    ["errors/invalid_post", "provider/unprocessable_entity"],
    ["errors/cant_send_message", "provider/unprocessable_entity"],
    ["errors/unexpected_error", "api/internal_error"],
    ["errors/provider_error", "provider/server_error"],
    ["errors/authentication_intent_error", "provider/server_error"],
    ["errors/no_client_session", "provider/server_error"],
    ["errors/no_channel", "provider/server_error"],
    ["errors/no_handler", "provider/server_error"],
    ["errors/network_down", "provider/server_error"],
    ["errors/service_unavailable", "provider/server_error"],
    ["errors/feature_not_implemented", "api/not_implemented"],
    ["errors/connection_limit_reached", "errors/limit_exceeded"],
    ["errors/too_many_requests", "provider/too_many_requests"],
  ];

  expect(aliasPairs.length).toBe(41);

  for (const [alias, base] of aliasPairs) {
    expect(UNIPILE_TYPE_TABLE[alias], `alias key "${alias}" must exist`).toBeDefined();
    expect(UNIPILE_TYPE_TABLE[base], `base key "${base}" must exist`).toBeDefined();
    expect(UNIPILE_TYPE_TABLE[alias], `"${alias}" must be the SAME object as "${base}", not a copy`).toBe(
      UNIPILE_TYPE_TABLE[base],
    );
  }

  // `api/insufficient_permissions` and `provider/insufficient_permissions`
  // are deliberately DIFFERENT rows (different code, different
  // disposition) — no v1 alias may ever collapse them together.
  expect(UNIPILE_TYPE_TABLE["api/insufficient_permissions"]).not.toBe(
    UNIPILE_TYPE_TABLE["provider/insufficient_permissions"],
  );
});

// ---------------------------------------------------------------------------
// 4. THE FIX, end to end, through U1's real v1-shaped fixtures. Each of
//    these was captured (or built from the reference) BEFORE this pass's
//    aliases existed, and each one's own `_note` field says so: without the
//    alias it falls through to UNKNOWN_TYPE_ROW. These tests assert the
//    fixed behaviour.
// ---------------------------------------------------------------------------

describe("v1 fixtures that used to fall through to UNKNOWN_TYPE_ROW now hit the correct row (the WPU3c wire-correctness fix)", () => {
  test("auth_invalid_credentials (401 errors/invalid_credentials) halts the seat via provider/invalid_credentials's row", () => {
    const c = classifyFixture("auth_invalid_credentials", "invitation_write");
    expect(c.code).toBe("auth_expired");
    expect(c.disposition).toBe("halt_seat");
    expect(c.reason).toBe("send:checkpoint");
    expect(c.code).not.toBe("unknown_type");
  });

  test("rate_limit_too_many_requests (429 errors/too_many_requests) defers via provider/too_many_requests's row — THE ONE 429 DECISION", () => {
    const c = classifyFixture("rate_limit_too_many_requests", "invitation_write");
    expect(c.code).toBe("rate_limit_provider");
    expect(c.reason).toBe("send:provider_429");
    expect(c.disposition).toBe("defer");
    expect(c.retryAfterSeconds).toBe(30);
    // Never the lighter, Unipile-gateway-only family — v1 gives no
    // discriminator between the two, and the conservative side is chosen on
    // purpose (see the module header in errors.ts).
    expect(c.code).not.toBe("rate_limit_api");
    expect(c.reason).not.toBe("send:api_429");
    expect(c.code).not.toBe("unknown_type");
  });

  test("repeated errors/too_many_requests escalates to a seat halt, exactly like provider/too_many_requests always did", () => {
    const base = classifyFixture("rate_limit_too_many_requests", "invitation_write");
    const stillDeferred = escalateProviderRateLimit(base, 1);
    expect(stillDeferred.disposition).toBe("defer");
    const halted = escalateProviderRateLimit(base, PROVIDER_RATE_LIMIT_HALT_THRESHOLD);
    expect(halted.disposition).toBe("halt_seat");
    expect(halted.reason).toBe("send:checkpoint");
  });

  test("api_500_unexpected_error (500 errors/unexpected_error) needs a human via api/internal_error's row", () => {
    const c = classifyFixture("api_500_unexpected_error", "invitation_write");
    expect(c.code).toBe("internal_error");
    expect(c.delivered).toBe("unknown");
    expect(c.disposition).toBe("needs_human");
    expect(c.cost).toBe(1);
    expect(c.code).not.toBe("unknown_type");
    expect(CERTAINLY_NOT_DELIVERED_CODES).not.toContain("internal_error");
  });

  test("invite_422_unprocessable_generic (422 errors/unprocessable_entity) matches DIRECTLY now, not by fallback coincidence", () => {
    const c = classifyFixture("invite_422_unprocessable_generic", "invitation_write");
    expect(c.code).toBe("unprocessable_entity");
    expect(c.disposition).toBe("needs_human");
    expect(c.providerType).toBe("errors/unprocessable_entity");
  });
});

// ---------------------------------------------------------------------------
// 5. 504 on a write is indeterminate; 504 on a read is an ordinary failure
//    with cost 0
// ---------------------------------------------------------------------------

describe("504 on a write is indeterminate; 504 on a read is an ordinary failure with cost 0", () => {
  test("gateway_request_timeout at invitation_write", () => {
    const c = classifyFixture("gateway_request_timeout", "invitation_write");
    expect(c.indeterminate).toBe(true);
    expect(c.delivered).toBe("unknown");
    expect(c.disposition).toBe("needs_human");
    expect(c.cost).toBe(1);
  });

  test("gateway_request_timeout at profile_read collapses to an ordinary deferred failure, never indeterminate", () => {
    const c = classifyFixture("gateway_request_timeout", "profile_read");
    expect(c.indeterminate).toBe(false);
    expect(c.disposition).toBe("defer");
    expect(c.cost).toBe(0);
  });

  // Round-two review finding: `isIndeterminateSend`'s `code === "timeout"`
  // check alone would already catch this fixture (it carries a recognised
  // `errors/request_timeout` type) — the SEPARATE `|| c.httpStatus === 504`
  // branch is what catches a genuine gateway 504 whose body carries no
  // recognised type at all (a Cloudflare/proxy HTML page, an empty body).
  // Proven directly on a synthetic body here, since no fixture in this
  // file's owned set carries an unparseable 504 body.
  test("a 504 with an unparseable body (no recognised type) is STILL indeterminate on a write, via the status-only branch", () => {
    const c = classifyResponse({
      status: 504,
      body: "<html><body>504 Gateway Time-out</body></html>",
      bodyRead: true,
      category: "invitation_write",
    });
    expect(c.code).toBe("unknown_type");
    expect(c.delivered).toBe("unknown");
    expect(c.disposition).toBe("needs_human");
    expect(c.cost).toBe(1);
    expect(c.indeterminate).toBe(true);
  });

  test("the same unparseable 504 body on a read collapses to an ordinary deferred failure, never indeterminate", () => {
    const c = classifyResponse({
      status: 504,
      body: "<html><body>504 Gateway Time-out</body></html>",
      bodyRead: true,
      category: "list_read",
    });
    expect(c.disposition).toBe("defer");
    expect(c.cost).toBe(0);
    expect(c.indeterminate).toBe(false);
  });
});

// ---------------------------------------------------------------------------
// 6. cannot_resend_yet terminates the step, per target, and leaves the seat
//    alone
// ---------------------------------------------------------------------------

test("cannot_resend_yet terminates the step, per target, and leaves the seat alone", () => {
  const c = classifyFixture("invite_422_cannot_resend_yet", "invitation_write");
  expect(c.disposition).toBe("terminate_step");
  expect(c.reason).toBe("sequence:invite_pending");
  expect(c.delivered).toBe("no");
});

// ---------------------------------------------------------------------------
// 7. limit_exceeded defers and consumes no attempt
// ---------------------------------------------------------------------------

test("limit_exceeded defers and consumes no attempt", () => {
  const limit = classifyFixture("invite_422_limit_exceeded", "invitation_write");
  expect(limit.disposition).toBe("defer");
  expect(limit.cost).toBe(0);
  expect(limit.delivered).toBe("no");
});

// ---------------------------------------------------------------------------
// 8. Every documented type maps to exactly one disposition and exactly one
//    delivered value (all 94 rows: 53 pre-existing + 41 WPU3c v1 aliases)
// ---------------------------------------------------------------------------

test("every documented type maps to exactly one disposition and exactly one delivered value", () => {
  const seenDisposition = new Map<UnipileErrorCode, string>();
  const seenDelivered = new Map<UnipileErrorCode, string>();

  for (const [type, row] of Object.entries(UNIPILE_TYPE_TABLE)) {
    const status = row.httpStatus ?? 422;
    const body = { type, status, title: type, detail: `synthetic:${type}`, req_id: "req_synthetic" };
    const c = classifyResponse({ status, body, bodyRead: true, category: "invitation_write" });

    expect(c.code, type).toBe(row.code);
    expect(c.delivered, type).toBe(row.delivered);
    expect(c.disposition, type).toBe(row.disposition);
    expect(c.reason, type).toBe(row.reason);
    // Checked against reasons.py's real closed list, not errors.ts's own
    // LEDGER_REASONS — see the comment on REAL_CLOSED_REASONS above.
    expect(REAL_CLOSED_REASONS, `reason "${row.reason}" for type "${type}" must be a real reasons.py reason`).toContain(row.reason);

    const priorDisposition = seenDisposition.get(row.code);
    if (priorDisposition !== undefined) {
      expect(priorDisposition, `code ${row.code} disagrees on disposition between rows`).toBe(row.disposition);
    }
    seenDisposition.set(row.code, row.disposition);

    const priorDelivered = seenDelivered.get(row.code);
    if (priorDelivered !== undefined) {
      expect(priorDelivered, `code ${row.code} disagrees on delivered between rows`).toBe(row.delivered);
    }
    seenDelivered.set(row.code, row.delivered);
  }
});

// ---------------------------------------------------------------------------
// 9. Exactly two classifications carry retry_once, and both are the network
//    write never happening
// ---------------------------------------------------------------------------

test("exactly two classifications carry retry_once, and both are the network write never happening", () => {
  const retryOnceCodes = new Set<UnipileErrorCode>();

  for (const row of Object.values(UNIPILE_TYPE_TABLE)) {
    if (row.disposition === "retry_once") retryOnceCodes.add(row.code);
  }
  for (const row of Object.values(UNIPILE_NETWORK_TABLE)) {
    if (row.disposition === "retry_once") retryOnceCodes.add(row.code);
  }
  const claimNeverSent = classifyClaimNeverSent("invitation_write");
  if (claimNeverSent.disposition === "retry_once") retryOnceCodes.add(claimNeverSent.code);

  expect(retryOnceCodes).toEqual(new Set<UnipileErrorCode>(["connection_failed", "claim_never_sent"]));
  expect(new Set(RETRY_ONCE_CODES)).toEqual(retryOnceCodes);
});

// Both retry_once rows mean "nothing was ever sent" (send:not_dispatched /
// outbox:claim_never_sent both document cost 0 in the reason vocabulary) —
// neither may consume a write attempt, or a row that never reached the wire
// would burn the same budget as one that did.
test("both retry_once rows carry cost 0: nothing was ever sent, nothing is charged", () => {
  const dnsFailure = new TypeError("getaddrinfo ENOTFOUND api64.unipile.com");
  const connectionFailed = classifyNetworkError(dnsFailure, "invitation_write");
  expect(connectionFailed.disposition).toBe("retry_once");
  expect(connectionFailed.cost).toBe(0);

  const claimNeverSent = classifyClaimNeverSent("invitation_write");
  expect(claimNeverSent.disposition).toBe("retry_once");
  expect(claimNeverSent.cost).toBe(0);
});

// ---------------------------------------------------------------------------
// 10. Round two F3 regression: the four that used to be on a retry list
// ---------------------------------------------------------------------------

test("round two F3 regression: the four that used to be on a retry list", () => {
  const blocked = classifyFixture("invite_422_blocked_recipient", "invitation_write");
  expect(blocked.disposition).toBe("terminate");
  expect(blocked.disposition).not.toBe("retry_once");

  // No dedicated fixture for cannot_invite_attendee in this file's owned
  // set — proven synthetically, same as the resource_not_found family
  // below.
  const invalidTarget = classifyResponse({
    status: 422,
    body: { type: "errors/cannot_invite_attendee", status: 422 },
    bodyRead: true,
    category: "invitation_write",
  });
  expect(invalidTarget.code).toBe("invalid_target");
  expect(invalidTarget.disposition).toBe("terminate");
  expect(invalidTarget.disposition).not.toBe("retry_once");

  const invalidMessage = classifyFixture("invite_422_invalid_message", "invitation_write");
  expect(invalidMessage.code).toBe("content_invalid");
  expect(invalidMessage.disposition).toBe("halt_campaign");
  expect(invalidMessage.disposition).not.toBe("retry_once");

  const alreadyConnected = classifyFixture("invite_422_already_connected", "invitation_write");
  expect(alreadyConnected.disposition).toBe("transition");
  expect(alreadyConnected.transitionTo).toBe("connected");
  expect(alreadyConnected.disposition).not.toBe("retry_once");

  const limitExceeded = classifyFixture("invite_422_limit_exceeded", "invitation_write");
  expect(limitExceeded.disposition).toBe("defer");
  expect(limitExceeded.disposition).not.toBe("retry_once");
});

// ---------------------------------------------------------------------------
// Extra coverage for the remaining fixtures this file owns: content
// rejections, the checkpoint, and the read-collapse passthrough for
// dispositions the rule does not touch.
// ---------------------------------------------------------------------------

test("a 400 content rejection halts the campaign, not the seat", () => {
  const c = classifyFixture("invite_400_too_many_characters", "invitation_write");
  expect(c.code).toBe("content_invalid");
  expect(c.disposition).toBe("halt_campaign");
  expect(c.delivered).toBe("no");
  expect(c.reason).toBe("send:rejected");
});

test("checkpoint_error halts the seat", () => {
  const c = classifyFixture("checkpoint_error", "invitation_write");
  expect(c.code).toBe("checkpoint");
  expect(c.disposition).toBe("halt_seat");
  expect(c.reason).toBe("send:checkpoint");
  expect(c.disposition).not.toBe("retry_once");
});

// start_chat_ok_422's own name is a misnomer inherited from the probe run
// that captured it (a "successful" start-chat call that Unipile answered
// with a 422): the real body is `errors/no_connection_with_recipient`, the
// bounce-equivalent transition this table's "Transitions" section covers.
test("start_chat_ok_422 (a real 422 on start-chat) transitions the lead back to invite_sent, never retried", () => {
  const c = classifyFixture("start_chat_ok_422", "message_write");
  expect(c.code).toBe("not_connected");
  expect(c.disposition).toBe("transition");
  expect(c.transitionTo).toBe("invite_sent");
  expect(c.reason).toBe("sequence:invite_pending");
});

// ---------------------------------------------------------------------------
// A Unipile-side 404 is not the same event as LinkedIn saying the recipient
// is gone (round-one review finding). Conflating the two used to mean a wrong
// API_PREFIX or account id terminated every lead in a run as `unreachable`,
// never retried, over a URL bug.
// ---------------------------------------------------------------------------

test("account_not_found_404 (real errors/resource_not_found) terminates the lead", () => {
  const c = classifyFixture("account_not_found_404", "invitation_write");
  expect(c.code).toBe("resource_not_found");
  expect(c.disposition).toBe("terminate");
  expect(c.delivered).toBe("no");
  expect(c.reason).toBe("sequence:unreachable");
});

test("provider/resource_not_found and errors/invalid_resource_identifier are distinct from the recipient-side 404 family", () => {
  const providerNotFound = classifyResponse({
    status: 404,
    body: { type: "provider/resource_not_found", status: 404 },
    bodyRead: true,
    category: "invitation_write",
  });
  expect(providerNotFound.code).toBe("resource_not_found");
  expect(providerNotFound.disposition).toBe("terminate");

  // The Unipile-side 404 (wrong route prefix, wrong account id, a Unipile
  // routing bug) — never terminate on this one, because it says nothing about
  // whether the recipient exists. `errors/invalid_resource_identifier` (v1's
  // own spelling, WPU3c alias) shares this exact row.
  const apiNotFound = classifyResponse({
    status: 404,
    body: { type: "api/resource_not_found", status: 404 },
    bodyRead: true,
    category: "invitation_write",
  });
  expect(apiNotFound.code).toBe("unipile_not_found");
  expect(apiNotFound.code).not.toBe("resource_not_found");
  expect(apiNotFound.disposition).toBe("needs_human");
  expect(apiNotFound.disposition).not.toBe("terminate");
  expect(apiNotFound.delivered).toBe("unknown");
  expect(apiNotFound.reason).toBe("record:maybe_sent");
  expect(REAL_CLOSED_REASONS).toContain(apiNotFound.reason);

  const invalidResourceIdentifier = classifyResponse({
    status: 404,
    body: { type: "errors/invalid_resource_identifier", status: 404 },
    bodyRead: true,
    category: "invitation_write",
  });
  // Same row (same code/delivered/disposition/reason) as api/resource_not_found
  // — `providerType` differs on purpose, since each carries the ACTUAL raw
  // type string the response sent, not the row's own key.
  expect(invalidResourceIdentifier.code).toBe(apiNotFound.code);
  expect(invalidResourceIdentifier.delivered).toBe(apiNotFound.delivered);
  expect(invalidResourceIdentifier.disposition).toBe(apiNotFound.disposition);
  expect(invalidResourceIdentifier.reason).toBe(apiNotFound.reason);
  expect(invalidResourceIdentifier.providerType).toBe("errors/invalid_resource_identifier");
});

test("the read collapse rule leaves terminate alone: a 404 on a read still terminates", () => {
  const notFound = classifyFixture("account_not_found_404", "profile_read");
  expect(notFound.code).toBe("resource_not_found");
  expect(notFound.disposition).toBe("terminate");
  expect(notFound.cost).toBe(0); // every read category is cost 0, terminate included
});

// ---------------------------------------------------------------------------
// THE NEST 404 (WPU3c step 4). A wrong-prefix route answers with Unipile
// gateway's bare "Cannot GET …" body — never RFC 7807, never an `errors/*`
// type. It must land on UNKNOWN_TYPE_ROW via the STATUS path, matching no
// `errors/*` key, and must never be read as evidence the lead or account is
// unreachable. Two real, sanitised fixtures carry exactly this body shape.
// ---------------------------------------------------------------------------

describe("a Nest 'Cannot GET' 404 (a wrong-prefix route, our own bug) classifies unknown_type/record:maybe_sent and matches no errors/* row", () => {
  test("chats_list_404 on a write", () => {
    const c = classifyFixture("chats_list_404", "invitation_write");
    expect(c.code).toBe("unknown_type");
    expect(c.providerType).toBe(null); // no `type` field exists on this body at all
    expect(c.disposition).toBe("needs_human");
    expect(c.delivered).toBe("unknown");
    expect(c.reason).toBe("record:maybe_sent");
    expect(REAL_CLOSED_REASONS).toContain(c.reason);
    // Never confused with the recipient-side 404 family: this body has no
    // `type` field at all, so it structurally cannot hit
    // `errors/resource_not_found` or `provider/resource_not_found` (both
    // `code: "resource_not_found"`, disposition `terminate`) — a URL bug
    // must never masquerade as evidence the recipient is gone.
    expect(c.code).not.toBe("resource_not_found");
    expect(c.disposition).not.toBe("terminate");
  });

  test("profile_recipient_a_404 on a read collapses to an ordinary deferred failure, never treated as the lead being unreachable", () => {
    const c = classifyFixture("profile_recipient_a_404", "profile_read");
    expect(c.code).toBe("unknown_type");
    expect(c.providerType).toBe(null);
    expect(c.disposition).toBe("defer");
    expect(c.delivered).toBe("no");
    expect(c.cost).toBe(0);
    // Specifically NOT terminate — a wrong url must never look like the
    // read-collapse-preserved "404 profile read still terminates" case
    // above, which fires only for a genuine RFC 7807 resource_not_found body.
    expect(c.disposition).not.toBe("terminate");
  });
});

// ---------------------------------------------------------------------------
// 11. A timeout, a 5xx or a dropped connection is never definite failure
// ---------------------------------------------------------------------------

test("a timeout, a 5xx or a dropped connection is never definite failure", () => {
  for (const [type, row] of Object.entries(UNIPILE_TYPE_TABLE)) {
    const isTimeoutOr5xx = (row.httpStatus !== null && row.httpStatus >= 500) || row.code === "timeout";
    if (!isTimeoutOr5xx) continue;

    expect(row.delivered, `${type} (code ${row.code}) should be delivered "unknown"`).toBe("unknown");
    expect(CERTAINLY_NOT_DELIVERED_CODES, `${row.code} must not be in the certainly-not-delivered list`).not.toContain(row.code);
  }

  expect(UNIPILE_NETWORK_TABLE.connection_dropped.delivered).toBe("unknown");
  expect(CERTAINLY_NOT_DELIVERED_CODES).not.toContain("connection_dropped");
  expect(CERTAINLY_NOT_DELIVERED_CODES).not.toContain("unknown_type");

  // A client-side AbortSignal firing on a WRITE is the same event as a provider 504
  // on that write — the request was on the wire and we stopped waiting for an answer
  // — so it must be indeterminate too, not just "unknown/needs_human" with the flag
  // left false (round two F3 / review finding on this exact asymmetry).
  const abortError = Object.assign(new Error("aborted"), { name: "AbortError" });
  const c = classifyNetworkError(abortError, "invitation_write");
  expect(c.delivered).toBe("unknown");
  expect(c.indeterminate).toBe(true);
  expect(c.disposition).toBe("needs_human");

  const timeoutError = Object.assign(new Error("timed out"), { name: "TimeoutError" });
  const c2 = classifyNetworkError(timeoutError, "invitation_write");
  expect(c2.delivered).toBe("unknown");
  expect(c2.indeterminate).toBe(true);

  // The identical timeout on a READ category still collapses to an ordinary
  // deferred failure — indeterminate is a write-path-only concept.
  const c3 = classifyNetworkError(abortError, "profile_read");
  expect(c3.indeterminate).toBe(false);
  expect(c3.disposition).toBe("defer");
});

// ---------------------------------------------------------------------------
// 12. A connection error before any byte was written is the only network
//    retry
// ---------------------------------------------------------------------------

test("a connection error before any byte was written is the only network retry", () => {
  const dnsFailure = new TypeError("getaddrinfo ENOTFOUND api64.unipile.com");
  const failed = classifyNetworkError(dnsFailure, "invitation_write");
  expect(failed.code).toBe("connection_failed");
  expect(failed.delivered).toBe("no");
  expect(failed.disposition).toBe("retry_once");
  expect(failed.reason).toBe("send:not_dispatched");
  expect(failed.cost).toBe(0);

  const dropped = classifyNetworkError(new TypeError("terminated"), "invitation_write");
  expect(dropped.code).toBe("connection_dropped");
  expect(dropped.delivered).toBe("unknown");
  expect(dropped.disposition).toBe("needs_human");

  // Every pattern is checked case-insensitively and as a substring.
  for (const pattern of PRE_CONNECT_ERROR_PATTERNS) {
    const err = new Error(`boom: ${pattern.toUpperCase()} happened`);
    const c = classifyNetworkError(err, "invitation_write");
    expect(c.code, `pattern "${pattern}" should classify as connection_failed`).toBe("connection_failed");
  }
});

// ---------------------------------------------------------------------------
// 13. No silent bucket
// ---------------------------------------------------------------------------

test("no silent bucket", () => {
  let arrived = 0;
  let stopped = 0;
  const passed = 0; // errors.ts classifies failures only; there is no "passed" outcome here.

  for (const file of Object.values(FIXTURES)) {
    for (const category of ALL_CATEGORIES) {
      arrived += 1;
      const c = classifyResponse({ status: file.status, body: file.body, bodyRead: true, headers: file.headers, category });
      expect(c).toBeDefined();
      expect(c.reason).toBeDefined();
      // Checked against reasons.py's real closed list (REAL_CLOSED_REASONS),
      // never against errors.ts's own LEDGER_REASONS — the prior version of
      // this check asserted membership in the package's own list, which is
      // exactly the self-referential test the round-one review called out as
      // unable to see LEDGER_REASONS's ten invented strings.
      expect(REAL_CLOSED_REASONS, `reason "${c.reason}" must be a real reasons.py reason`).toContain(c.reason);
      stopped += 1;
    }
  }

  for (const [type, row] of Object.entries(UNIPILE_TYPE_TABLE)) {
    for (const category of ALL_CATEGORIES) {
      arrived += 1;
      const status = row.httpStatus ?? 422;
      const c = classifyResponse({
        status,
        body: { type, status, title: type },
        bodyRead: true,
        category,
      });
      expect(c).toBeDefined();
      expect(REAL_CLOSED_REASONS, `reason "${c.reason}" for type "${type}" must be a real reasons.py reason`).toContain(c.reason);
      stopped += 1;
    }
  }

  expect(arrived).toBe(passed + stopped);
  expect(stopped).toBeGreaterThan(0);
});

// ---------------------------------------------------------------------------
// 14. Every fixture this file owns is referenced, and the ownership split
//    against unipile.test.ts (a sibling WPU3c unit) is exact and disjoint.
// ---------------------------------------------------------------------------

test("every fixture this file owns is referenced", () => {
  // FIXTURE_OWNERSHIP's entries carry the on-disk ".json" suffix; this
  // file's own bookkeeping (FIXTURES_BY_NAME, touchedFixtures) strips it at
  // load time, so compare on the bare basename throughout.
  const ownedErrors = FIXTURE_OWNERSHIP.errors.map((name) => basename(name));
  const ownedUnipile = FIXTURE_OWNERSHIP.unipile.map((name) => basename(name));

  for (const name of ownedErrors) {
    expect(touchedFixtures, `fixture "${name}" is owned by errors.test.ts but was never read by a named test`).toContain(name);
  }

  const globbedNames = new Set(Object.keys(FIXTURES_BY_NAME));
  const declaredNames = new Set([...ownedErrors, ...ownedUnipile]);
  expect(declaredNames).toEqual(globbedNames);

  const overlap = ownedErrors.filter((name) => ownedUnipile.includes(name));
  expect(overlap, "errors.test.ts and unipile.test.ts must own disjoint fixture sets").toEqual([]);
});
