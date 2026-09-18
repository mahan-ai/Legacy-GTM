// TEST-ONLY. Nothing here reaches outside this file: no import.meta.glob, no fs, no
// path module, no network, no fixture literals. The fixture table is a constructor
// argument, which is what keeps every non-test module under convex/ self-contained and
// keeps the fixture JSON out of the deploy bundle (PRD 10.2 WPU3; PRD 10.3).
//
// WPU3c re-cut (decisions.md 2026-09-18 14:20, "Wire contract is Unipile v1"): this
// module now serves the v1 corpus under fixtures/unipile/fake/ — 16 real fixtures
// copied byte-for-byte from fixtures/unipile/real/ (WPU3b's pinned live evidence), 3
// more copied byte-for-byte from fixtures/unipile/live/, and a set of v1-shaped
// inferred fixtures built from the SAME shape those real siblings show, or from
// Unipile's own v1 reference where no real sibling exists. Every file's own `_source`
// field says which; see fixtures/unipile/fake/README.md for the two-marker law. The
// 36 legacy top-level fixtures (fixtures/unipile/*.json) are UNTOUCHED — they are
// v2-shaped, tools/linkedin/probe/taxonomy.py still reads them as its own separate
// `INFERRED_DIR` regression job, and nothing new reads them.
//
// Tests load fixtures themselves with
//   import.meta.glob("../../fixtures/unipile/fake/*.json", { eager: true })
// and pass the resulting { path -> module } table into `new FakeUnipile(...)`, then
// install the fake with `vi.stubGlobal("fetch", fake.fetch)`.
//
// This module imports nothing from ./errors or ./unipile.

/** One fixture file's parsed shape. `_source` is provenance metadata; the fake never
 * reads it — only `status`, `headers` and `body` drive the response it builds. A real
 * fixture file also carries `_captured` and often `_call`/`_note`/`_observations`/
 * `_redactions`; an inferred one carries `_reference` and `_note`. None of those extra
 * `_`-prefixed keys are typed here (this type is deliberately loose about them) —
 * `fixtures/unipile/fake/README.md` is the source of truth for what they mean, and
 * `_source` itself is the only field this file, or any test, needs to branch on. */
export type FixtureFile = {
  status: number;
  headers: Record<string, string>;
  body: unknown;
  _source: string;
};

/** Keys are the raw import.meta.glob paths (e.g.
 * "../../fixtures/unipile/fake/invite_ok_with_note.json"); basenames are derived from
 * them. */
export type FixtureTable = Record<string, FixtureFile>;

export type RouteOpts = {
  /** Overrides the fixture's own status for this response. */
  status?: number;
  /** Merged over the fixture's own headers for this response. */
  headers?: Record<string, string>;
  /** `on()`: how many times this standing route may still match before it stops
   *  matching (default: unlimited). `enqueue()`: how many copies of this one-shot
   *  response to push onto the FIFO queue (default: 1). */
  times?: number;
};

/**
 * `body` is normalised at the point of capture, per the request's real Content-Type,
 * so a test never has to parse a multipart blob or an opaque `unknown` to see what a
 * write actually carried:
 *
 * - A JSON body (unipile.ts's `sendInvitation`, `withdrawInvitation`, `getAccount`,
 *   etc.) is recorded as the PARSED object.
 * - A `multipart/form-data` body (unipile.ts's `startChatFromInbox`/`sendMessage`
 *   under the v1 re-cut, both of which POST as `FormData`) is recorded as
 *   `Record<string, string[]>` — one entry per field name, one array element per
 *   repeated part, exactly the shape `tools/linkedin/probe/http.py`'s `Multipart`
 *   lets `test_http.py` assert against (`call.body.attendees_ids` reads as
 *   `["ACoAA…"]`, field by field, never a boundary-delimited string a test has to
 *   parse itself).
 * - A body that is neither (a GET/DELETE with no body, or a body this file's
 *   `extractBody` could not read) is recorded as `undefined`.
 */
export type RecordedCall = {
  method: string;
  url: string;
  headers: Record<string, string>;
  body: unknown;
  at: number;
};

type StandingRoute = {
  method: string;
  pattern: string | RegExp;
  fixtureBasename: string;
  opts: RouteOpts;
  timesLeft: number;
};

type QueuedResponse = {
  fixtureBasename: string;
  opts: RouteOpts;
};

function basenameOf(rawPath: string): string {
  const parts = rawPath.split("/");
  return parts[parts.length - 1] ?? rawPath;
}

function isRequestLike(input: unknown): input is Request {
  return (
    typeof input === "object" &&
    input !== null &&
    typeof (input as Request).url === "string" &&
    typeof (input as Request).method === "string" &&
    typeof (input as Request).headers === "object"
  );
}

function headersToRecord(headers: HeadersInit | Headers): Record<string, string> {
  const out: Record<string, string> = {};
  if (typeof (headers as Headers).forEach === "function") {
    (headers as Headers).forEach((value, key) => {
      out[key.toLowerCase()] = value;
    });
    return out;
  }
  if (Array.isArray(headers)) {
    for (const [key, value] of headers) out[String(key).toLowerCase()] = String(value);
    return out;
  }
  for (const [key, value] of Object.entries(headers as Record<string, string>)) {
    out[key.toLowerCase()] = String(value);
  }
  return out;
}

function extractRequestParts(
  input: RequestInfo | URL,
  init?: RequestInit,
): { method: string; url: string; headers: Record<string, string> } {
  let url: string;
  let method = "GET";
  let headers: Record<string, string> = {};

  if (typeof input === "string") {
    url = input;
  } else if (input instanceof URL) {
    url = input.toString();
  } else if (isRequestLike(input)) {
    url = input.url;
    method = input.method;
    headers = headersToRecord(input.headers);
  } else {
    url = String(input);
  }

  if (init?.method) method = init.method;
  if (init?.headers) headers = { ...headers, ...headersToRecord(init.headers) };

  return { method: method.toUpperCase(), url, headers };
}

/** True in every runtime this suite actually runs in (Vitest/Node, and the Convex
 * default runtime, both of which implement the Fetch API's `FormData`) — guarded
 * anyway so a body this file never expects to see (a runtime with no `FormData` at
 * all) falls through to "not a FormData" rather than throwing on the `instanceof`
 * check itself. */
function isFormData(value: unknown): value is FormData {
  return typeof FormData !== "undefined" && value instanceof FormData;
}

/** One entry per field NAME, one array element per repeated PART — the conventional
 * form-data encoding for an array field (`tools/linkedin/probe/http.py`'s `Multipart`
 * docstring: "A list value is encoded as one repeated part per item"), and the exact
 * shape `startChatFromInbox`'s `attendees_ids` and both chat writes' other fields need
 * a test to assert against field by field. A `File`/`Blob` part (never sent by this
 * transport — every v1 chat write is text-only fields) stringifies to its `name`
 * rather than being silently dropped, so a test still sees SOMETHING recorded instead
 * of a missing key. */
function normalizeFormData(form: FormData): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  for (const [key, value] of form.entries()) {
    const str = typeof value === "string" ? value : (value as File).name ?? String(value);
    (out[key] ??= []).push(str);
  }
  return out;
}

async function extractBody(input: RequestInfo | URL, init?: RequestInit): Promise<unknown> {
  // Case 1: the body rides on `init` directly — the common shape for every call this
  // transport makes (`fetchImpl(url, { method, headers, body, signal })` in
  // unipile.ts's `request()`; nothing in this codebase constructs a `Request` object
  // by hand and passes it as `input`).
  if (init && init.body != null) {
    if (isFormData(init.body)) return normalizeFormData(init.body);
    if (typeof init.body === "string") {
      try {
        return JSON.parse(init.body);
      } catch {
        return init.body;
      }
    }
    // Some other BodyInit (Blob, ArrayBuffer, ReadableStream, URLSearchParams) — none
    // of which this transport ever sends. Recorded as unreadable rather than guessed.
    return undefined;
  }

  // Case 2: a `Request` object was passed as `input` with no separate `init` — reads
  // its own body according to its own Content-Type, since a multipart body must go
  // through `.formData()` (`.text()` on it returns the raw boundary-delimited bytes,
  // not something a test can assert field-by-field against).
  if (typeof input !== "string" && !(input instanceof URL) && isRequestLike(input)) {
    try {
      const cloned = typeof input.clone === "function" ? input.clone() : input;
      const contentType = headersToRecord(cloned.headers)["content-type"] ?? "";
      if (contentType.includes("multipart/form-data")) {
        return normalizeFormData(await cloned.formData());
      }
      const raw = await cloned.text();
      if (!raw) return undefined;
      try {
        return JSON.parse(raw);
      } catch {
        return raw;
      }
    } catch {
      return undefined;
    }
  }

  return undefined;
}

/**
 * A response table the tests install as `fetch` with `vi.stubGlobal("fetch", fake.fetch)`.
 * Records every call, serves fixtures from a table the constructor is handed, and throws
 * loudly — never falls through to a default — when a test forgot to arm a route.
 */
export class FakeUnipile {
  private readonly fixturesByBasename = new Map<string, FixtureFile>();
  private readonly routes: StandingRoute[] = [];
  private readonly queue: QueuedResponse[] = [];
  private pendingThrow: Error | null = null;

  readonly calls: RecordedCall[] = [];
  private readonly _usedFixtures = new Set<string>();

  constructor(fixtures: FixtureTable) {
    for (const [rawPath, file] of Object.entries(fixtures)) {
      const basename = basenameOf(rawPath);
      if (this.fixturesByBasename.has(basename)) {
        throw new Error(
          `FakeUnipile: duplicate fixture basename "${basename}" (from "${rawPath}")`,
        );
      }
      this.fixturesByBasename.set(basename, file);
    }
  }

  get usedFixtures(): ReadonlySet<string> {
    return this._usedFixtures;
  }

  /** Arms a standing route: every matching call is served this fixture until `opts.times`
   * (default: unlimited) is exhausted, at which point the route stops matching. Registration
   * order is match order; the first still-live route that matches wins. */
  on(method: string, pathPattern: string | RegExp, fixtureBasename: string, opts: RouteOpts = {}): this {
    this.routes.push({
      method: method.toUpperCase(),
      pattern: pathPattern,
      fixtureBasename,
      opts,
      timesLeft: opts.times ?? Infinity,
    });
    return this;
  }

  /** Queues a one-shot FIFO response, consumed before any standing route is even checked.
   * `opts.times` (default 1) pushes that many copies. */
  enqueue(fixtureBasename: string, opts: RouteOpts = {}): this {
    const copies = opts.times ?? 1;
    for (let i = 0; i < copies; i++) {
      this.queue.push({ fixtureBasename, opts });
    }
    return this;
  }

  /** The very next call rejects with `err` instead of returning a response. Consumed on use. */
  throwNext(err: Error): this {
    this.pendingThrow = err;
    return this;
  }

  /** Clears recorded calls, used-fixture tracking, the enqueued FIFO and any armed
   * throwNext. Standing routes registered via `on()` are the instance's fixed contract
   * for this test file and are NOT cleared — re-arm them with a fresh `new FakeUnipile(...)`
   * if a test needs a clean routing table too. */
  reset(): void {
    this.calls.length = 0;
    this._usedFixtures.clear();
    this.queue.length = 0;
    this.pendingThrow = null;
  }

  /**
   * Throws if `secret` appears anywhere in ANY recorded call's headers or body —
   * across the whole call history, not just the most recent one. This is for a
   * secret that should NEVER legitimately appear in an outbound Unipile call at all
   * (`UNIPILE_WEBHOOK_SECRET`, or a `createHostedAuthLink()` result's bearer-token
   * `url`), never for `cfg.apiKey` itself, which legitimately rides in every call's
   * `X-API-KEY` header — asserting that would fail on every single call and prove
   * nothing. A no-op on an empty/falsy `secret` (nothing to search for).
   */
  assertNoSecret(secret: string): void {
    if (!secret) return;
    for (const call of this.calls) {
      const headerHit = Object.entries(call.headers).some(
        ([key, value]) => key.includes(secret) || value.includes(secret),
      );
      const bodyText =
        typeof call.body === "string" ? call.body : call.body === undefined ? "" : JSON.stringify(call.body);
      if (headerHit || bodyText.includes(secret)) {
        throw new Error(
          `FakeUnipile.assertNoSecret: a secret value leaked into a recorded call (${call.method} ${call.url})`,
        );
      }
    }
  }

  private resolveFixture(basename: string): FixtureFile {
    const file = this.fixturesByBasename.get(basename);
    if (!file) {
      throw new Error(`FakeUnipile: no fixture loaded with basename "${basename}"`);
    }
    return file;
  }

  private serve(basename: string, opts: RouteOpts): Response {
    const file = this.resolveFixture(basename);
    this._usedFixtures.add(basename);
    return new Response(JSON.stringify(file.body), {
      status: opts.status ?? file.status,
      headers: {
        "content-type": "application/json",
        ...file.headers,
        ...opts.headers,
      },
    });
  }

  /** Bound arrow property (not a method), so `vi.stubGlobal("fetch", fake.fetch)` keeps
   * `this` intact even though `fetch` is invoked with no receiver. */
  readonly fetch: typeof fetch = (async (
    input: RequestInfo | URL,
    init?: RequestInit,
  ): Promise<Response> => {
    const { method, url, headers } = extractRequestParts(input, init);
    const body = await extractBody(input, init);

    this.calls.push({ method, url, headers, body, at: Date.now() });

    if (this.pendingThrow) {
      const err = this.pendingThrow;
      this.pendingThrow = null;
      throw err;
    }

    const queued = this.queue.shift();
    if (queued) {
      return this.serve(queued.fixtureBasename, queued.opts);
    }

    for (const route of this.routes) {
      if (route.timesLeft <= 0) continue;
      if (route.method !== method) continue;
      const matches =
        typeof route.pattern === "string" ? url.includes(route.pattern) : route.pattern.test(url);
      if (!matches) continue;
      route.timesLeft -= 1;
      return this.serve(route.fixtureBasename, route.opts);
    }

    throw new Error(`FakeUnipile: no route or fixture armed for ${method} ${url}`);
  }) as typeof fetch;
}

/**
 * Single source of truth for "every fixture is referenced by at least one named test":
 * the two sibling suites (errors.test.ts, unipile.test.ts) run in separate modules and
 * cannot share state, so this constant is what each one's coverage assertion checks
 * itself against, and what a third test (in either sibling) can diff against the live
 * glob of `fixtures/unipile/fake/*.json` to catch a fixture added or renamed without
 * updating this map. `union(errors, unipile)` MUST equal every basename in that glob
 * (`fixtures/unipile/fake/README.md`'s file list, minus `README.md` itself) — this is
 * a hard contract both sibling suites assert, so a basename is never added, dropped or
 * renamed here without the other two units' instructions changing too.
 *
 * WPU3c re-cut: every basename below is v1-shaped, under `fixtures/unipile/fake/`. The
 * split follows the pre-existing convention — `unipile` holds the success-path and
 * pagination-structure fixtures `unipile.test.ts` drives the twelve transport methods
 * with; `errors` holds every fixture whose `body` is an error envelope (an RFC 7807
 * `{status, type, title, detail}` object, or the bare NestJS "Cannot GET" 404 shape)
 * that `errors.test.ts` classifies. `start_chat_ok_422.json` is named "ok" for its
 * call (a real, otherwise-successful start-chat attempt) but its BODY is a 422 error —
 * it belongs to `errors`, not `unipile`, by that same shape rule.
 */
export const FIXTURE_OWNERSHIP: { errors: readonly string[]; unipile: readonly string[] } = {
  errors: [
    "account_not_found_404.json",
    "api_500_unexpected_error.json",
    "auth_invalid_credentials.json",
    "checkpoint_error.json",
    "chats_list_404.json",
    "gateway_request_timeout.json",
    "invite_400_too_many_characters.json",
    "invite_422_already_connected.json",
    "invite_422_blocked_recipient.json",
    "invite_422_cannot_resend_yet.json",
    "invite_422_invalid_message.json",
    "invite_422_limit_exceeded.json",
    "invite_422_unprocessable_generic.json",
    "profile_recipient_a_404.json",
    "rate_limit_too_many_requests.json",
    "start_chat_ok_422.json",
  ],
  unipile: [
    "account_get.json",
    "account_get_after.json",
    "accounts_list.json",
    "accounts_list_cursor.json",
    "accounts_list_empty.json",
    "chat_messages_page.json",
    "chat_messages_page_received.json",
    "chats_list.json",
    "chats_list_empty.json",
    "hosted_accounts_link_created.json",
    "invitations_sent_page.json",
    "invitations_sent_page_after.json",
    "invitations_sent_page_empty.json",
    "invite_ok_no_note.json",
    "invite_ok_with_note.json",
    "invite_ok_with_usage.json",
    "profile_recipient_a.json",
    "profile_recipient_b.json",
    "relations_page.json",
    "relations_page_empty.json",
    "webhook_created.json",
    "webhooks_list.json",
    "webhooks_list_populated.json",
    "withdraw_invitation_ok.json",
  ],
};

// ---------------------------------------------------------------------------
// WPU3c's own closed vocabulary — TEST-ONLY, never deployed.
// ---------------------------------------------------------------------------
//
// `reasons.ts` (`tools/linkedin/reasons.py` is its source) is the LinkedIn engine's
// one closed ledger vocabulary, and neither file is in this unit's allowed-files list
// — WPU3c cannot add to it here, and tools/CLAUDE.md's law ("a new way to drop a row
// means adding the code first") means no production code in this package may invent a
// new ledger reason on its own either. Two genuinely new signals this package's own
// behavior change needs a name for have nowhere else to live:
//
// 1. The webhook shared-secret verification (decisions.md 2026-09-18 14:20) collapses
//    two distinct causes — no header at all, and a header that does not match — into
//    ONE existing closed code, `events:bad_signature` (`reasons.ts`'s `EVENTS_STOPS`),
//    exactly the way `errors.ts` already reuses existing codes rather than inventing
//    ones (its own module comment: a prior version invented ten strings that exist
//    nowhere in `reasons.py`). `WPU3C_STOPS` names the two SCENARIOS a test can label
//    without pretending they are two different PRODUCTION reasons — both still stamp
//    `events:bad_signature` on the ledger row itself.
// 2. Building this corpus surfaced a real contract question (this file's own
//    `FIXTURE_OWNERSHIP` comment and `fixtures/unipile/fake/README.md`'s "open
//    findings" section): `errors.ts`'s `UNIPILE_TYPE_TABLE` keys several rows under an
//    `api/*`/`provider/*` namespace the real v1 reference never uses (everything is
//    `errors/*`), and marks two rows' `httpStatus` as `null` where the reference gives
//    a concrete code. `WPU3C_FLAGS` names these two DIFF SHAPES so `errors.test.ts`
//    can assert "this fixture exposes a known type-table gap" as a labelled fact
//    instead of a bare `expect(...).not.toBe(...)` a future reader has no way to
//    connect back to this finding.
//
// OPEN ISSUE (flagged in this unit's result, not resolved here): both lists are
// UNRECONCILED with `reasons.py`/`reasons.ts` — exactly `errors.ts`'s own precedent for
// `send:not_dispatched` and `outbox:claim_never_sent`. Whoever next owns `reasons.py`
// or `errors.ts` decides whether either list's codes graduate into a real closed
// list, get folded into an existing one, or stay test-only for good.

/** Sorted, `as const`, one quoted code per line — matching `reasons.ts`'s own
 * convention even though this list is not parsed by `test_reasons.py` (it mirrors
 * nothing; there is no Python counterpart, on purpose — see the module comment
 * above). */
export const WPU3C_STOPS = ["webhook:missing_secret", "webhook:secret_mismatch"] as const;
export type Wpu3cStop = (typeof WPU3C_STOPS)[number];

/** Informational only, same convention as `reasons.ts`'s `GOVERN_FLAGS`: a flag never
 * changes a row's fate and never enters a ledger's `balance()`. */
export const WPU3C_FLAGS = ["errors:type_namespace_unreconciled", "unipile:route_diverges_from_probe"] as const;
export type Wpu3cFlag = (typeof WPU3C_FLAGS)[number];
