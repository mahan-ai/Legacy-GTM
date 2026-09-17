/// <reference types="vite/client" />

// Round two F3's regression suite for the two-field error taxonomy
// (context/process/12-linkedin-engine-prd.md §5.5, §5.6; WPU3 unit
// "errors.ts, the two-field taxonomy"). No network: every classification
// here runs on plain objects, either loaded from the fixture table below or
// synthesised straight from `UNIPILE_TYPE_TABLE`/`UNIPILE_NETWORK_TABLE`.
//
// This file owns nothing under tools/linkedin/fixtures/unipile/ or
// convex/fakeUnipile.ts — those are sibling WPU3 units. The last test
// imports `FIXTURE_OWNERSHIP` from `./fakeUnipile` to prove this file
// references every fixture it is assigned.

import { describe, expect, test } from "vitest";
import {
  CERTAINLY_NOT_DELIVERED_CODES,
  LEDGER_REASONS,
  PRE_CONNECT_ERROR_PATTERNS,
  PROVIDER_RATE_LIMIT_HALT_THRESHOLD,
  READ_CATEGORIES,
  RETRY_ONCE_CODES,
  UNIPILE_NETWORK_TABLE,
  UNIPILE_TYPE_TABLE,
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
// fakeUnipile.ts is a sibling WPU3 unit's file (FakeUnipile, the response
// table). This file touches nothing in it except FIXTURE_OWNERSHIP, read
// for test 13's coverage check.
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

// NOTE the path is `../fixtures/...`, ONE LEVEL, not the `../../fixtures/...`
// the PRD scope text writes: this test file lives at tools/linkedin/convex/,
// so `../..` would resolve to tools/ and the glob would silently return {}.
const FIXTURES = import.meta.glob("../fixtures/unipile/*.json", {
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

// Tracks which fixtures a named test actually read, for test 12's ownership
// check — the same shape the ledger law wants: every row accounted for, not
// just a count.
const touchedFixtures = new Set<string>();

function readFixture(name: string): FixtureFile {
  const file = FIXTURES_BY_NAME[name];
  if (!file) {
    throw new Error(`fixture "${name}" not found under ../fixtures/unipile/ (have: ${Object.keys(FIXTURES_BY_NAME).join(", ")})`);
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
//    fail loudly, never silently return {}.
// ---------------------------------------------------------------------------

test("the fixture glob loads exactly 36 files", () => {
  expect(Object.keys(FIXTURES).length).toBe(36);
});

// A prior version of this list invented ten of its fourteen strings — none of
// them existed in reasons.py, and this file's own "no silent bucket" test
// (below) only ever checked membership in LEDGER_REASONS itself, so the
// mismatch was invisible to the suite (round-one review finding). Fixed:
// LEDGER_REASONS is now exactly the eight real reasons.py strings
// errors.ts's terminal (non-retry_once) classifications actually cite, and
// every one of them is verified against the real closed list, not against
// itself.
test("LEDGER_REASONS is exactly eight strings, no more, no fewer, and every one is a real reasons.py reason", () => {
  expect(LEDGER_REASONS.length).toBe(8);
  expect(new Set(LEDGER_REASONS).size).toBe(8);
  for (const reason of LEDGER_REASONS) {
    expect(REAL_CLOSED_REASONS, `"${reason}" must be a real reasons.py/reasons.ts reason`).toContain(reason);
  }
});

// ---------------------------------------------------------------------------
// 2. 504 on a write is indeterminate; 504 on a read is an ordinary failure
//    with cost 0
// ---------------------------------------------------------------------------

describe("504 on a write is indeterminate; 504 on a read is an ordinary failure with cost 0", () => {
  test("invite_504_timeout at invitation_write", () => {
    const c = classifyFixture("invite_504_timeout", "invitation_write");
    expect(c.indeterminate).toBe(true);
    expect(c.delivered).toBe("unknown");
    expect(c.disposition).toBe("needs_human");
    expect(c.cost).toBe(1);
  });

  test("invite_504_timeout at profile_read", () => {
    const c = classifyFixture("invite_504_timeout", "profile_read");
    expect(c.indeterminate).toBe(false);
    expect(c.disposition).toBe("defer");
    expect(c.cost).toBe(0);
  });

  test("send_message_504 at message_write", () => {
    const c = classifyFixture("send_message_504", "message_write");
    expect(c.indeterminate).toBe(true);
    expect(c.delivered).toBe("unknown");
    expect(c.disposition).toBe("needs_human");
    expect(c.cost).toBe(1);
  });

  // Round-two review finding: the two fixtures above both carry a clean,
  // recognised `type`, so `isIndeterminateSend`'s old `code === "timeout"`
  // check happened to catch them — but PRD line 3370 / note 03 §(a.3) define
  // the class as "`errors/request_timeout` **or HTTP 504**", and a real
  // gateway 504 (Cloudflare/proxy HTML page, empty body, or any body whose
  // `type` we do not hold) never parses to `code: "timeout"` at all — it
  // falls through `classifyResponse` to `UNKNOWN_TYPE_ROW`
  // (`code: "unknown_type"`). This fixture is exactly that: a 504 whose body
  // is a non-JSON HTML string, matching no RFC 7807 envelope.
  test("gateway_504_html (a 504 with an unparseable body) is indeterminate on a write", () => {
    const c = classifyFixture("gateway_504_html", "invitation_write");
    expect(c.code).toBe("unknown_type");
    expect(c.delivered).toBe("unknown");
    expect(c.disposition).toBe("needs_human");
    expect(c.cost).toBe(1);
    expect(c.indeterminate).toBe(true);
  });

  test("gateway_504_html on a read collapses to an ordinary deferred failure, never indeterminate", () => {
    const c = classifyFixture("gateway_504_html", "list_read");
    expect(c.disposition).toBe("defer");
    expect(c.cost).toBe(0);
    expect(c.indeterminate).toBe(false);
  });
});

// ---------------------------------------------------------------------------
// 3. cannot_resend_yet terminates the step, per target, and leaves the seat
//    alone
// ---------------------------------------------------------------------------

test("cannot_resend_yet terminates the step, per target, and leaves the seat alone", () => {
  const c = classifyFixture("invite_422_cannot_resend_yet", "invitation_write");
  expect(c.disposition).toBe("terminate_step");
  expect(c.reason).toBe("sequence:invite_pending");
  expect(c.delivered).toBe("no");
});

// ---------------------------------------------------------------------------
// 4. limit_exceeded defers and consumes no attempt
// ---------------------------------------------------------------------------

test("limit_exceeded defers and consumes no attempt", () => {
  const limit = classifyFixture("invite_422_limit_exceeded", "invitation_write");
  expect(limit.disposition).toBe("defer");
  expect(limit.cost).toBe(0);
  expect(limit.delivered).toBe("no");

  const rateLimited = classifyFixture("429_api_too_many_requests", "invitation_write");
  expect(rateLimited.disposition).toBe("defer");
  expect(rateLimited.retryAfterSeconds).toBe(60);
});

// ---------------------------------------------------------------------------
// 5. Every documented type maps to exactly one disposition and exactly one
//    delivered value
// ---------------------------------------------------------------------------

test("every documented type maps to exactly one disposition and exactly one delivered value", () => {
  const seenDisposition = new Map<UnipileErrorCode, string>();
  const seenDelivered = new Map<UnipileErrorCode, string>();

  for (const [type, row] of Object.entries(UNIPILE_TYPE_TABLE)) {
    const status = row.httpStatus ?? 422;
    const body = { type, status, title: type, detail: `synthetic:${type}`, req_id: "req_synthetic" };
    const c = classifyResponse({ status, body, bodyRead: true, category: "invitation_write" });

    expect(c.code).toBe(row.code);
    expect(c.delivered).toBe(row.delivered);
    expect(c.disposition).toBe(row.disposition);
    expect(c.reason).toBe(row.reason);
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
// 6. Exactly two classifications carry retry_once, and both are the network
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
// 7. Round two F3 regression: the four that used to be on a retry list
// ---------------------------------------------------------------------------

test("round two F3 regression: the four that used to be on a retry list", () => {
  const blocked = classifyFixture("invite_422_blocked_recipient", "invitation_write");
  expect(blocked.disposition).toBe("terminate");
  expect(blocked.disposition).not.toBe("retry_once");

  const invalidTarget = classifyFixture("invite_422_cannot_invite_attendee", "invitation_write");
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
// Extra coverage for the remaining fixtures this file owns (see test 13):
// content/request rejections, checkpoints, a 5xx, and the read-collapse
// passthrough for dispositions the rule does not touch.
// ---------------------------------------------------------------------------

test("a 400 content rejection halts the campaign, not the seat", () => {
  const c = classifyFixture("invite_400_too_many_characters", "invitation_write");
  expect(c.code).toBe("content_invalid");
  expect(c.disposition).toBe("halt_campaign");
  expect(c.delivered).toBe("no");
  expect(c.reason).toBe("send:rejected");
});

test("every checkpoint fixture halts the seat, whichever checkpoint type fired", () => {
  for (const name of ["checkpoint_2fa", "checkpoint_captcha", "checkpoint_try_another_way"]) {
    const c = classifyFixture(name, "invitation_write");
    expect(c.code, name).toBe("checkpoint");
    expect(c.disposition, name).toBe("halt_seat");
    expect(c.reason, name).toBe("send:checkpoint");
    expect(c.disposition, name).not.toBe("retry_once");
  }
});

// ---------------------------------------------------------------------------
// A Unipile-side 404 is not the same event as LinkedIn saying the recipient
// is gone (round-one review finding). Conflating the two used to mean a wrong
// API_PREFIX or account id terminated every lead in a run as `unreachable`,
// never retried, over a URL bug.
// ---------------------------------------------------------------------------

test("provider/resource_not_found and errors/resource_not_found terminate the lead; api/resource_not_found does not", () => {
  const providerNotFound = classifyResponse({
    status: 404,
    body: { type: "provider/resource_not_found", status: 404 },
    bodyRead: true,
    category: "invitation_write",
  });
  expect(providerNotFound.code).toBe("resource_not_found");
  expect(providerNotFound.disposition).toBe("terminate");
  expect(providerNotFound.delivered).toBe("no");
  expect(providerNotFound.reason).toBe("sequence:unreachable");

  // The spelling PRD §5.5's own table and note 03 §(c) row 6 actually name for
  // the recipient-side bounce. Previously absent from UNIPILE_TYPE_TABLE
  // entirely, which meant a real response using this spelling fell through to
  // UNKNOWN_TYPE_ROW (`needs_human`) instead of terminating.
  const errorsNotFound = classifyResponse({
    status: 404,
    body: { type: "errors/resource_not_found", status: 404 },
    bodyRead: true,
    category: "invitation_write",
  });
  expect(errorsNotFound.code).toBe("resource_not_found");
  expect(errorsNotFound.disposition).toBe("terminate");
  expect(errorsNotFound.reason).toBe("sequence:unreachable");

  // The Unipile-side 404 (wrong route prefix, wrong account id, a Unipile
  // routing bug) — never terminate on this one, because it says nothing about
  // whether the recipient exists.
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
});

test("a bare 500 is delivered unknown, needs a human, and is never on the certainly-not-delivered list", () => {
  const c = classifyFixture("500_internal", "invitation_write");
  expect(c.code).toBe("internal_error");
  expect(c.delivered).toBe("unknown");
  expect(c.disposition).toBe("needs_human");
  expect(c.cost).toBe(1);
  expect(CERTAINLY_NOT_DELIVERED_CODES).not.toContain("internal_error");
});

test("the read collapse rule leaves terminate and defer alone: a 404 profile read still terminates, a provider 429 poll still defers", () => {
  const notFound = classifyFixture("profile_not_found_404", "profile_read");
  expect(notFound.code).toBe("resource_not_found");
  expect(notFound.disposition).toBe("terminate");
  expect(notFound.cost).toBe(0); // every read category is cost 0, terminate included

  const rateLimitedPoll = classifyFixture("relations_429_provider", "list_read");
  expect(rateLimitedPoll.code).toBe("rate_limit_provider");
  expect(rateLimitedPoll.disposition).toBe("defer");
  expect(rateLimitedPoll.cost).toBe(0);
});

// ---------------------------------------------------------------------------
// 8. A timeout, a 5xx or a dropped connection is never definite failure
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
// 9. A connection error before any byte was written is the only network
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
// 10. The generic 422 fails closed and keeps Q2 open
// ---------------------------------------------------------------------------

test("the generic 422 fails closed and keeps Q2 open", () => {
  const c = classifyFixture("invite_422_unprocessable_generic", "invitation_write");
  expect(c.code).toBe("unprocessable_entity");
  expect(c.disposition).toBe("needs_human");
});

// ---------------------------------------------------------------------------
// 11. Repeated provider 429 escalates to a seat halt
// ---------------------------------------------------------------------------

test("repeated provider 429 escalates to a seat halt", () => {
  const base = classifyFixture("429_provider_too_many_requests", "invitation_write");
  expect(base.code).toBe("rate_limit_provider");
  expect(base.disposition).toBe("defer");

  const stillDeferred = escalateProviderRateLimit(base, 1);
  expect(stillDeferred.disposition).toBe("defer");

  const halted = escalateProviderRateLimit(base, PROVIDER_RATE_LIMIT_HALT_THRESHOLD);
  expect(halted.disposition).toBe("halt_seat");
  expect(halted.reason).toBe("send:checkpoint");
});

// ---------------------------------------------------------------------------
// 12. No silent bucket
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
// 13. Every fixture this file owns is referenced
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
