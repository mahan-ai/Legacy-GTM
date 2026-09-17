// TEST-ONLY. Nothing here reaches outside this file: no import.meta.glob, no fs, no
// path module, no network, no fixture literals. The fixture table is a constructor
// argument, which is what keeps every non-test module under convex/ self-contained and
// keeps the fixture JSON out of the deploy bundle (PRD 10.2 WPU3; PRD 10.3).
//
// Tests load fixtures themselves with
//   import.meta.glob("../../fixtures/unipile/*.json", { eager: true })
// and pass the resulting { path -> module } table into `new FakeUnipile(...)`, then
// install the fake with `vi.stubGlobal("fetch", fake.fetch)`.
//
// This module imports nothing from ./errors or ./unipile.

/** One fixture file's parsed shape. `_source` is provenance metadata; the fake never
 * reads it — only `status`, `headers` and `body` drive the response it builds. */
export type FixtureFile = {
  status: number;
  headers: Record<string, string>;
  body: unknown;
  _source: string;
};

/** Keys are the raw import.meta.glob paths (e.g.
 * "../../fixtures/unipile/invite_ok.json"); basenames are derived from them. */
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

async function extractBody(input: RequestInfo | URL, init?: RequestInit): Promise<unknown> {
  let raw: string | undefined;

  if (init && init.body != null) {
    raw = typeof init.body === "string" ? init.body : undefined;
  } else if (typeof input !== "string" && !(input instanceof URL) && isRequestLike(input)) {
    try {
      const cloned = typeof input.clone === "function" ? input.clone() : input;
      raw = await cloned.text();
    } catch {
      raw = undefined;
    }
  }

  if (!raw) return undefined;
  try {
    return JSON.parse(raw);
  } catch {
    return raw;
  }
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
 * glob to catch a fixture added or renamed without updating this map.
 */
export const FIXTURE_OWNERSHIP: { errors: readonly string[]; unipile: readonly string[] } = {
  errors: [
    "profile_not_found_404.json",
    "invite_422_already_connected.json",
    "invite_422_cannot_resend_yet.json",
    "invite_422_limit_exceeded.json",
    "invite_422_cannot_invite_attendee.json",
    "invite_422_blocked_recipient.json",
    "invite_422_invalid_message.json",
    "invite_422_unprocessable_generic.json",
    "invite_400_too_many_characters.json",
    "invite_504_timeout.json",
    "send_message_504.json",
    "gateway_504_html.json",
    "relations_429_provider.json",
    "429_api_too_many_requests.json",
    "429_provider_too_many_requests.json",
    "500_internal.json",
    "checkpoint_2fa.json",
    "checkpoint_captcha.json",
    "checkpoint_try_another_way.json",
  ],
  unipile: [
    "profile_third_degree.json",
    "profile_first_degree.json",
    "invite_ok.json",
    "invite_ok_with_usage_90.json",
    "invites_sent_page.json",
    "invites_sent_after_accept.json",
    "relations_page.json",
    "relations_page_unchanged.json",
    "start_chat_ok.json",
    "send_message_ok.json",
    "messages_page_inbound_reply.json",
    "messages_page_our_invitation_echo.json",
    "messages_page_human_sent.json",
    "account_running.json",
    "account_disconnected.json",
    "account_errored_proxy.json",
    "account_locked.json",
  ],
};
