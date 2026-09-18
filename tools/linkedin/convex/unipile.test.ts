/// <reference types="vite/client" />
//
// convex/unipile.test.ts — WPU3-U3's own tests for the eleven-method transport.
//
// FakeUnipile and FIXTURE_OWNERSHIP are a sibling unit's file (`./fakeUnipile`);
// this file touches nothing in it except those two exports. `FakeUnipile.calls[].headers`
// are lowercased by its own `headersToRecord` (it accepts any fetch call shape, a real
// `Headers`, an array, or a plain object), so every header assertion below reads a
// lowercase key even though `unipile.ts` itself sends "X-API-KEY" and "User-Agent" in
// their documented casing.

import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import {
  API_PREFIX,
  createHostedAuthLink,
  getAccount,
  getProfile,
  listAccounts,
  listChatMessages,
  listChats,
  listRelations,
  listSentInvitations,
  normalizeBaseUrl,
  sendInvitation,
  sendMessage,
  startChatFromInbox,
  withdrawInvitation,
  type UnipileConfig,
} from "./unipile";
import { FakeUnipile, FIXTURE_OWNERSHIP, type FixtureTable } from "./fakeUnipile";

// NOTE the path is `../fixtures/...`, ONE LEVEL, not the `../../fixtures/...` the PRD
// scope text writes: this file lives at tools/linkedin/convex/, so `../..` would
// resolve to tools/ and the glob would silently return {}. Test 1 below is what
// catches that if it ever regresses.
const RAW_FIXTURES = import.meta.glob("../fixtures/unipile/*.json", {
  eager: true,
  import: "default",
}) as FixtureTable;

function basenameOf(rawPath: string): string {
  return rawPath.split("/").pop() ?? rawPath;
}

const GLOBBED_BASENAMES = Object.keys(RAW_FIXTURES).map(basenameOf).sort();

// Derived from a bare DSN through the normaliser, not hardcoded with the scheme
// already spliced on — this is what "dsn_double_scheme" round-two review test
// coverage below is guarding, and a hardcoded `https://…` baseUrl here would
// make that bug invisible to the whole suite (round-two review finding, WPU3b
// run 2026-09-18's contract_diffs).
const cfg: UnipileConfig = {
  baseUrl: normalizeBaseUrl("api64.unipile.com:19404"),
  apiKey: "test-secret-do-not-log-me",
  accountId: "acct-1",
};

let fake: FakeUnipile;

// Every test below gets its own FakeUnipile (so a per-test `fake.calls` length
// assertion means what it says), but "every fixture this file owns is referenced …
// by the end of the file" (the fixture-ownership test) is a whole-file property.
// This accumulates `usedFixtures` across every test's own fake instance so that one
// property can be checked without making `fake.calls` mean something different in
// every other test.
const usedFixturesAcrossFile = new Set<string>();

beforeEach(() => {
  fake = new FakeUnipile(RAW_FIXTURES);
  vi.stubGlobal("fetch", fake.fetch);
});

afterEach(() => {
  for (const name of fake.usedFixtures) usedFixturesAcrossFile.add(name);
  vi.unstubAllGlobals();
});

test("the fixture glob loads all 36 fixtures", () => {
  // A bad glob path resolves to tools/ and returns {} silently. This is the loud
  // failure that catches it before any other test runs.
  expect(Object.keys(RAW_FIXTURES)).toHaveLength(36);
});

describe("normalizeBaseUrl never doubles the scheme", () => {
  // WPU3b run 2026-09-18's contract_diffs ("dsn_double_scheme"): the real .env
  // value of UNIPILE_DSN already carries "https://", and the prior
  // `` `https://${env.UNIPILE_DSN}` `` build produced `https://https://...`
  // against that real value. Both accepted DSN shapes must resolve to the
  // exact same baseUrl, and neither may ever gain a second scheme.
  test("a bare host:port gets https:// prepended", () => {
    expect(normalizeBaseUrl("api64.unipile.com:19404")).toBe("https://api64.unipile.com:19404");
  });

  test("a DSN that already carries a scheme is left alone, not doubled", () => {
    expect(normalizeBaseUrl("https://api64.unipile.com:19404")).toBe("https://api64.unipile.com:19404");
  });

  test("an http:// scheme is also recognised and left alone", () => {
    expect(normalizeBaseUrl("http://localhost:4000")).toBe("http://localhost:4000");
  });

  test("both accepted DSN shapes resolve to the same baseUrl", () => {
    expect(normalizeBaseUrl("api64.unipile.com:19404")).toBe(
      normalizeBaseUrl("https://api64.unipile.com:19404"),
    );
  });
});

describe("path and header shape", () => {
  test("every method builds the documented v2 path and sends the documented headers", async () => {
    const identifier = "ACoAABexampleIdentifier01";
    const providerId = "ACoAABproviderId1234567";
    const chatId = "chat-1";

    fake.enqueue("profile_first_degree.json");
    await getProfile(cfg, { identifier });

    fake.enqueue("invite_ok.json");
    await sendInvitation(cfg, { userId: providerId });

    fake.enqueue("invite_ok.json");
    await withdrawInvitation(cfg, { requestId: "req-1" });

    fake.enqueue("invites_sent_page.json");
    await listSentInvitations(cfg, {});

    fake.enqueue("relations_page.json");
    await listRelations(cfg, {});

    fake.enqueue("start_chat_ok.json");
    await startChatFromInbox(cfg, { userIds: [providerId], text: "hi" });

    fake.enqueue("send_message_ok.json");
    await sendMessage(cfg, { chatId, text: "hi" });

    fake.enqueue("relations_page.json");
    await listChats(cfg, {});

    fake.enqueue("messages_page_inbound_reply.json");
    await listChatMessages(cfg, { chatId });

    fake.enqueue("account_running.json");
    await getAccount(cfg, { accountId: cfg.accountId });

    fake.enqueue("account_running.json");
    await listAccounts(cfg, {});

    // Response shape doesn't matter for this test (it only asserts on the
    // outgoing call), so a real fixture stands in rather than a one-off
    // synthetic table just for the path/header check.
    fake.enqueue("invite_ok.json");
    await createHostedAuthLink(cfg, {
      providers: ["LINKEDIN"],
      expiresOn: "2026-09-25T00:00:00.000Z",
      successRedirectUrl: "https://gtm-ingest.vercel.app/",
    });

    const expectedUrls = [
      `${cfg.baseUrl}${API_PREFIX}/${cfg.accountId}/users/${encodeURIComponent(identifier)}`,
      `${cfg.baseUrl}${API_PREFIX}/${cfg.accountId}/users/me/relation-requests`,
      `${cfg.baseUrl}${API_PREFIX}/${cfg.accountId}/users/me/relation-requests/req-1/cancel`,
      `${cfg.baseUrl}${API_PREFIX}/${cfg.accountId}/users/me/relation-requests?type=sent`,
      `${cfg.baseUrl}${API_PREFIX}/${cfg.accountId}/users/me/relations`,
      `${cfg.baseUrl}${API_PREFIX}/${cfg.accountId}/inboxes/CLASSIC_PRIMARY/chats/send`,
      `${cfg.baseUrl}${API_PREFIX}/${cfg.accountId}/chats/${chatId}/messages/send`,
      `${cfg.baseUrl}${API_PREFIX}/${cfg.accountId}/chats`,
      `${cfg.baseUrl}${API_PREFIX}/${cfg.accountId}/chats/${chatId}/messages`,
      `${cfg.baseUrl}${API_PREFIX}/accounts/${cfg.accountId}`,
      `${cfg.baseUrl}${API_PREFIX}/accounts`,
      `${cfg.baseUrl}${API_PREFIX}/hosted/accounts/link`,
    ];

    expect(fake.calls).toHaveLength(expectedUrls.length);
    fake.calls.forEach((call, i) => {
      expect(call.url).toBe(expectedUrls[i]);
      expect(call.headers["x-api-key"]).toBe(cfg.apiKey);
      expect(call.headers["accept"]).toBe("application/json");
      expect(call.headers["user-agent"]).toBeTruthy();
    });
  });
});

describe("the invitation body", () => {
  test("an invitation with no note omits the message field entirely", async () => {
    fake.enqueue("invite_ok.json");
    await sendInvitation(cfg, { userId: "ACoAABproviderId1234567" });
    expect(fake.calls[0].body).not.toHaveProperty("message");

    fake.enqueue("invite_ok.json");
    await sendInvitation(cfg, { userId: "ACoAABproviderId1234567", message: "" });
    expect(fake.calls[1].body).not.toHaveProperty("message");

    fake.enqueue("invite_ok.json");
    await sendInvitation(cfg, { userId: "ACoAABproviderId1234567", message: "hello there" });
    expect(fake.calls[2].body).toMatchObject({ message: "hello there" });
  });
});

describe("the usage log", () => {
  test("invite_ok and invite_ok_with_usage_90", async () => {
    const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});

    fake.enqueue("invite_ok.json");
    const first = await sendInvitation(cfg, { userId: "ACoAABproviderId1234567" });
    expect(first.ok).toBe(true);
    if (first.ok) {
      expect(first.data.invitationId).toBeTruthy();
      expect(first.usagePercent).toBeNull();
    }
    expect(logSpy).not.toHaveBeenCalled();

    fake.enqueue("invite_ok_with_usage_90.json");
    const second = await sendInvitation(cfg, { userId: "ACoAABproviderId1234567" });
    expect(second.ok).toBe(true);
    if (second.ok) {
      expect(second.usagePercent).toBe(90);
    }
    expect(logSpy).toHaveBeenCalledTimes(1);
    const [line] = logSpy.mock.calls[0];
    expect(String(line)).not.toContain(cfg.apiKey);

    logSpy.mockRestore();
  });
});

describe("timeout classification depends on the category, not the status alone", () => {
  test("a 504 on a write returns a failure whose classification is indeterminate and charged", async () => {
    fake.enqueue("send_message_504.json");
    const message = await sendMessage(cfg, { chatId: "chat-1", text: "hi" });
    expect(message.ok).toBe(false);
    if (!message.ok) {
      expect(message.error.indeterminate).toBe(true);
      expect(message.error.delivered).toBe("unknown");
      expect(message.error.cost).toBe(1);
    }

    fake.enqueue("invite_504_timeout.json");
    const invite = await sendInvitation(cfg, { userId: "ACoAABproviderId1234567" });
    expect(invite.ok).toBe(false);
    if (!invite.ok) {
      expect(invite.error.indeterminate).toBe(true);
      expect(invite.error.delivered).toBe("unknown");
      expect(invite.error.cost).toBe(1);
    }

    // The SAME 504 envelope served to a read (profile_read) is an ordinary failure,
    // never indeterminate: isIndeterminateSend is narrow to write categories only.
    fake.enqueue("invite_504_timeout.json");
    const profile = await getProfile(cfg, { identifier: "someone" });
    expect(profile.ok).toBe(false);
    if (!profile.ok) {
      expect(profile.error.indeterminate).toBe(false);
      expect(profile.error.disposition).toBe("defer");
      expect(profile.error.cost).toBe(0);
    }
  });
});

describe("never throws, never retries", () => {
  test("the transport never throws and never retries", async () => {
    fake.enqueue("500_internal.json");
    const r500 = await sendMessage(cfg, { chatId: "chat-1", text: "hi" });
    expect(r500.ok).toBe(false);
    expect(fake.calls).toHaveLength(1);

    fake.enqueue("429_api_too_many_requests.json");
    const r429 = await sendMessage(cfg, { chatId: "chat-1", text: "hi" });
    expect(r429.ok).toBe(false);
    expect(fake.calls).toHaveLength(2);

    fake.enqueue("profile_not_found_404.json");
    const r404 = await getProfile(cfg, { identifier: "gone" });
    expect(r404.ok).toBe(false);
    expect(fake.calls).toHaveLength(3);

    fake.throwNext(new TypeError("getaddrinfo ENOTFOUND api64.unipile.com"));
    const rNetwork = await getProfile(cfg, { identifier: "unreachable-host" });
    expect(rNetwork.ok).toBe(false);
    expect(fake.calls).toHaveLength(4);
  });
});

describe("network-error classification", () => {
  test("a pre-connect network failure is retry_once; a post-write drop is not", async () => {
    // Both calls go through a WRITE category (sendMessage): retry_once only
    // survives on a write — the read-collapse rule (errors.ts) turns it into
    // `defer` on a read category, which is a different, already-covered case.
    fake.throwNext(new TypeError("getaddrinfo ENOTFOUND api64.unipile.com"));
    const preConnect = await sendMessage(cfg, { chatId: "chat-1", text: "hi" });
    expect(preConnect.ok).toBe(false);
    if (!preConnect.ok) {
      expect(preConnect.error.disposition).toBe("retry_once");
    }

    fake.throwNext(new TypeError("terminated"));
    const postWrite = await sendMessage(cfg, { chatId: "chat-1", text: "hi" });
    expect(postWrite.ok).toBe(false);
    if (!postWrite.ok) {
      expect(postWrite.error.disposition).toBe("needs_human");
      expect(postWrite.error.delivered).toBe("unknown");
    }
  });
});

describe("local guards", () => {
  test("start-chat refuses a group", async () => {
    const result = await startChatFromInbox(cfg, {
      userIds: ["ACoAABone1234567", "ACoAABtwo1234567"],
      text: "hi",
    });
    expect(result.ok).toBe(false);
    expect(fake.calls).toHaveLength(0);
    // A caller-side argument mistake halts the campaign for a human to look at the
    // caller — it must NEVER read as "this lead is unreachable" (terminate /
    // sequence:unreachable), which would permanently stop a real, reachable person.
    if (!result.ok) {
      expect(result.error.disposition).toBe("halt_campaign");
      expect(result.error.reason).toBe("send:rejected");
    }
  });

  test("sendInvitation refuses a slug or URL instead of a provider id", async () => {
    const result = await sendInvitation(cfg, { userId: "https://www.linkedin.com/in/someone" });
    expect(result.ok).toBe(false);
    expect(fake.calls).toHaveLength(0);
    if (!result.ok) {
      expect(result.error.disposition).toBe("halt_campaign");
      expect(result.error.reason).toBe("send:rejected");
    }
  });
});

describe("a 2xx with a missing or malformed body never throws", () => {
  // A real Unipile response is never `null`, but any 2xx with a body the transport
  // cannot read (a truncated proxy response, a body-less 204-shaped 200) is not ruled
  // out, and dereferencing `.invitation_id` etc. straight off it is exactly what threw
  // before this fix. No real fixture on disk models this deliberately-broken shape, so
  // this one small table entry is synthesised inline rather than added to the 35 real
  // fixtures (and their ownership lists) that every OTHER test in this file shares.
  const malformedTable: FixtureTable = {
    ...RAW_FIXTURES,
    "synthetic/null_body_ok.json": { status: 200, headers: {}, body: null, _source: "test-only" },
  };

  test("sendInvitation, startChatFromInbox and sendMessage fail instead of throwing", async () => {
    const malformedFake = new FakeUnipile(malformedTable);
    vi.stubGlobal("fetch", malformedFake.fetch);

    malformedFake.enqueue("null_body_ok.json");
    const invite = await sendInvitation(cfg, { userId: "ACoAABproviderId1234567" });
    expect(invite.ok).toBe(false);
    if (!invite.ok) {
      expect(invite.error.disposition).toBe("needs_human");
      expect(invite.error.delivered).toBe("unknown");
    }

    malformedFake.enqueue("null_body_ok.json");
    const chat = await startChatFromInbox(cfg, { userIds: ["ACoAABproviderId1234567"], text: "hi" });
    expect(chat.ok).toBe(false);

    malformedFake.enqueue("null_body_ok.json");
    const message = await sendMessage(cfg, { chatId: "chat-1", text: "hi" });
    expect(message.ok).toBe(false);
  });

  // Round-one review finding: getProfile/getAccount returned request()'s result
  // unchanged, so a null (or otherwise malformed) 2xx body came back `ok: true`
  // typed as a real UnipileProfile/UnipileAccount — the exact lie malformedOkBody
  // exists to catch on the write side. WPU5's accept check
  // (`result.data.network_distance`) and WPU7's seat-health check
  // (`data.status`/`data.is_locked`) would throw on first read instead of this
  // file's stated "NEVER throws" contract.
  // getProfile/getAccount are READ categories, so the read-collapse rule
  // (errors.ts) turns the underlying `needs_human` into an ordinary `defer` —
  // a failed read is retried on its own cadence, never parked for a human.
  // The bug this guards against is the throw, not the disposition: before the
  // fix these two returned `ok: true` with a null/string `.data` typed as a
  // real profile/account, which is what threw on first field access.
  test("getProfile and getAccount fail instead of throwing on a null or malformed body", async () => {
    const malformedFake = new FakeUnipile(malformedTable);
    vi.stubGlobal("fetch", malformedFake.fetch);

    malformedFake.enqueue("null_body_ok.json");
    const profile = await getProfile(cfg, { identifier: "someone" });
    expect(profile.ok).toBe(false);
    if (!profile.ok) {
      expect(profile.error.disposition).toBe("defer");
      expect(profile.error.delivered).toBe("no");
    }

    malformedFake.enqueue("null_body_ok.json");
    const account = await getAccount(cfg, { accountId: cfg.accountId });
    expect(account.ok).toBe(false);
    if (!account.ok) {
      expect(account.error.disposition).toBe("defer");
      expect(account.error.delivered).toBe("no");
    }
  });

  // A non-JSON 2xx body (a truncated proxy response that isn't even valid JSON)
  // parses to the raw string, not null — a second malformed shape distinct from
  // the null-body case above, and one `typeof body === "object"` alone would miss.
  test("getProfile fails instead of throwing on a non-JSON 2xx body", async () => {
    const nonJsonTable: FixtureTable = {
      ...RAW_FIXTURES,
      "synthetic/non_json_ok.json": { status: 200, headers: {}, body: "not-json-<html>", _source: "test-only" },
    };
    const nonJsonFake = new FakeUnipile(nonJsonTable);
    vi.stubGlobal("fetch", nonJsonFake.fetch);

    nonJsonFake.enqueue("non_json_ok.json");
    const profile = await getProfile(cfg, { identifier: "someone" });
    expect(profile.ok).toBe(false);
    if (!profile.ok) {
      expect(profile.error.disposition).toBe("defer");
    }
  });
});

describe("a malformed or wrongly-shaped list page is an error, never a silent empty page", () => {
  // Round-one review finding: requestPage did `result.data?.data ?? []`, so an
  // unreadable body (null), a non-JSON body (raw string), or a wrongly-shaped
  // envelope ALL came back `ok: true` with zero items and a null cursor —
  // indistinguishable from a genuinely empty final page. PRD §5.5 treats
  // absence from `relation-requests?type=sent` as evidence an invitation was
  // sent and accepted; a malformed page silently reading as "everything
  // resolved" would clear the withdrawal sweep's targets right along with it
  // (review F6: "incomplete invitation snapshots are unknown, not
  // disappearance").
  //
  // List routes are all READ categories, so the read-collapse rule turns the
  // underlying `needs_human` into `defer` — the point of this test is that the
  // page comes back `ok: false` at all, never that a malformed list read is
  // treated more harshly than any other failed read.
  const malformedListTable: FixtureTable = {
    ...RAW_FIXTURES,
    "synthetic/null_body_ok.json": { status: 200, headers: {}, body: null, _source: "test-only" },
  };

  test("a null body on a list route fails instead of paging as empty", async () => {
    const malformedFake = new FakeUnipile(malformedListTable);
    vi.stubGlobal("fetch", malformedFake.fetch);

    malformedFake.enqueue("null_body_ok.json");
    const page = await listSentInvitations(cfg, {});
    expect(page.ok).toBe(false);
    if (!page.ok) {
      expect(page.error.disposition).toBe("defer");
      expect(page.error.delivered).toBe("no");
    }
  });

  // WPU3b's live probe (run 2026-09-18) settled the wire shape as
  // `{object, items, cursor}` — see `requestPage`'s doc comment. The
  // `data`/`next_cursor` shape this file used to assume was NEVER confirmed
  // against a live call, and no test proves a live deployment ever sends it,
  // so `requestPage` carries no legacy branch for it: this shape is now the
  // thing that must fail as malformed rather than page as empty, the exact
  // inverse of what this test asserted before the live probe.
  test("the legacy data/next_cursor envelope fails instead of paging as empty", async () => {
    const legacyShapedTable: FixtureTable = {
      ...RAW_FIXTURES,
      "synthetic/legacy_shaped_page.json": {
        status: 200,
        headers: {},
        // No `items` array at all, so the old `result.data?.data ?? []` read
        // this as a genuinely empty page.
        body: { data: [{ id: "should-not-be-silently-dropped" }], next_cursor: null },
        _source: "test-only",
      },
    };
    const legacyFake = new FakeUnipile(legacyShapedTable);
    vi.stubGlobal("fetch", legacyFake.fetch);

    legacyFake.enqueue("legacy_shaped_page.json");
    const page = await listRelations(cfg, {});
    expect(page.ok).toBe(false);
    if (!page.ok) {
      expect(page.error.disposition).toBe("defer");
    }
  });

  test("a genuinely empty final page (items: [], cursor: null) still succeeds", async () => {
    const emptyPageTable: FixtureTable = {
      ...RAW_FIXTURES,
      "synthetic/empty_final_page.json": {
        status: 200,
        headers: {},
        body: { object: "RelationRequestsList", items: [], cursor: null },
        _source: "test-only",
      },
    };
    const emptyFake = new FakeUnipile(emptyPageTable);
    vi.stubGlobal("fetch", emptyFake.fetch);

    emptyFake.enqueue("empty_final_page.json");
    const page = await listSentInvitations(cfg, {});
    expect(page.ok).toBe(true);
    if (page.ok) {
      expect(page.data.items).toEqual([]);
      expect(page.data.cursor).toBeNull();
    }
  });
});

describe("/accounts models total_count and status_counts; other list routes don't", () => {
  // WPU3b live probe (run 2026-09-18): GET /accounts is the one list route
  // evidenced to carry `total_count` and a per-status `status_counts` object
  // alongside `items`/`cursor` (fixtures/unipile/live/accounts_list_empty.json).
  // `listAccounts` surfaces both; every other list route's `Page<T>` contract
  // stays exactly `{items, cursor}` because nothing evidences the extra
  // fields existing anywhere else.
  test("listAccounts surfaces totalCount and statusCounts when the wire body carries them", async () => {
    const accountsWithCountsTable: FixtureTable = {
      ...RAW_FIXTURES,
      "synthetic/accounts_list_page.json": {
        status: 200,
        headers: {},
        body: {
          object: "AccountList",
          items: [
            {
              object: "Account",
              id: "acc_test_seat",
              type: "LINKEDIN",
              status: "running",
              is_locked: false,
            },
          ],
          cursor: null,
          total_count: 1,
          status_counts: { OK: 1, CONNECTING: 0, CREDENTIALS: 0, STOPPED: 0 },
        },
        _source: "test-only",
      },
    };
    const accountsFake = new FakeUnipile(accountsWithCountsTable);
    vi.stubGlobal("fetch", accountsFake.fetch);

    accountsFake.enqueue("accounts_list_page.json");
    const page = await listAccounts(cfg, {});
    expect(page.ok).toBe(true);
    if (page.ok) {
      expect(page.data.items).toHaveLength(1);
      expect(page.data.totalCount).toBe(1);
      expect(page.data.statusCounts).toEqual({ OK: 1, CONNECTING: 0, CREDENTIALS: 0, STOPPED: 0 });
    }
  });

  test("a list route with no total_count/status_counts fields comes back null, not thrown", async () => {
    fake.enqueue("relations_page.json");
    const page = await listRelations(cfg, {});
    expect(page.ok).toBe(true);
    if (page.ok) {
      expect(page.data.totalCount).toBeNull();
      expect(page.data.statusCounts).toBeNull();
    }
  });
});

describe("list routes page and parse", () => {
  test("list routes page and parse", async () => {
    fake.enqueue("invites_sent_page.json");
    const page1 = await listSentInvitations(cfg, {});
    expect(page1.ok).toBe(true);
    if (page1.ok) {
      expect(page1.data.items).toHaveLength(8);
      expect(page1.data.cursor).not.toBeNull();
      // Round-two review finding: a v2 `RelationRequest` carries its join key
      // and public slug under a nested `user` object (note 05 §1.2), never as
      // the v1 `invited_user_id`/`invited_user_public_id` flat fields — those
      // do not exist on a real v2 response and must not be assumed present.
      for (const item of page1.data.items) {
        expect(typeof item.id).toBe("string");
        expect(typeof item.created_at).toBe("number");
        expect(item.user).toBeDefined();
        expect(typeof item.user.id).toBe("string");
        expect((item as Record<string, unknown>).invited_user_id).toBeUndefined();
      }
    }

    fake.enqueue("invites_sent_after_accept.json");
    const page2 = await listSentInvitations(cfg, {
      cursor: page1.ok ? (page1.data.cursor ?? undefined) : undefined,
    });
    expect(page2.ok).toBe(true);
    if (page2.ok) {
      expect(page2.data.items).toHaveLength(3);
      expect(page2.data.cursor).toBeNull();
    }

    fake.enqueue("relations_page.json");
    const relations = await listRelations(cfg, {});
    expect(relations.ok).toBe(true);
    if (relations.ok) {
      expect(relations.data.items.length).toBeGreaterThan(0);
      for (const relation of relations.data.items) {
        expect(typeof relation.created_at).toBe("number");
        // Round-two review finding: a v2 `UserRelation` has no top-level
        // `member_id`/`member_urn`/`connection_urn`/`public_identifier` — v2
        // does not expose `member_urn` at all (note 05 §1.1), and the rest of
        // those v1 flat fields live under `user` here instead.
        expect(relation.user).toBeDefined();
        expect(typeof relation.user.id).toBe("string");
        expect((relation as Record<string, unknown>).member_id).toBeUndefined();
        expect((relation as Record<string, unknown>).member_urn).toBeUndefined();
        expect((relation as Record<string, unknown>).connection_urn).toBeUndefined();
      }
    }

    fake.enqueue("relations_page_unchanged.json");
    const relationsUnchanged = await listRelations(cfg, {});
    expect(relationsUnchanged.ok).toBe(true);
    if (relationsUnchanged.ok) {
      for (const relation of relationsUnchanged.data.items) {
        expect(typeof relation.created_at).toBe("number");
      }
    }

    for (const fixtureName of [
      "messages_page_inbound_reply.json",
      "messages_page_our_invitation_echo.json",
      "messages_page_human_sent.json",
    ]) {
      fake.enqueue(fixtureName);
      const result = await listChatMessages(cfg, { chatId: "chat-1" });
      expect(result.ok).toBe(true);
      if (result.ok) {
        // The transport reads is_sender and message_type faithfully and never
        // interprets them — the reply rule itself belongs to WPU5's sequence engine.
        for (const message of result.data.items) {
          expect(typeof message.is_sender).toBe("boolean");
          expect([
            "MESSAGE",
            "INVITATION",
            "INMAIL",
            "INMAIL_REPLY",
            "INMAIL_DECLINE",
            "INMAIL_ACCEPT",
            null,
          ]).toContain(message.message_type);
        }
      }
    }
  });
});

describe("listSentInvitations pages by offset, not just cursor", () => {
  test("offset is forwarded on the query string", async () => {
    fake.enqueue("invites_sent_page.json");
    await listSentInvitations(cfg, { offset: 20 });
    expect(fake.calls[0].url).toContain("offset=20");
  });
});

describe("account reads", () => {
  test("account reads carry both axes", async () => {
    for (const fixtureName of [
      "account_running.json",
      "account_disconnected.json",
      "account_errored_proxy.json",
      "account_locked.json",
    ]) {
      fake.enqueue(fixtureName);
      const result = await getAccount(cfg, { accountId: cfg.accountId });
      expect(result.ok).toBe(true);
      if (result.ok) {
        expect(typeof result.data.status).toBe("string");
        expect(typeof result.data.is_locked).toBe("boolean");
      }
    }

    fake.enqueue("account_locked.json");
    const locked = await getAccount(cfg, { accountId: cfg.accountId });
    // A locked account comes back 200 with is_locked true. The transport carries no
    // policy: it is NOT turned into a failure here.
    expect(locked.ok).toBe(true);
    if (locked.ok) {
      expect(locked.data.is_locked).toBe(true);
    }
  });
});

describe("profile reads", () => {
  test("profile reads", async () => {
    fake.enqueue("profile_third_degree.json");
    const third = await getProfile(cfg, { identifier: "third-degree-person" });
    expect(third.ok).toBe(true);
    if (third.ok) {
      expect(third.data.network_distance).toBe("THIRD_DEGREE");
    }

    fake.enqueue("profile_first_degree.json");
    const first = await getProfile(cfg, { identifier: "first-degree-person" });
    expect(first.ok).toBe(true);
    if (first.ok) {
      expect(first.data.network_distance).toBe("FIRST_DEGREE");
    }

    fake.enqueue("profile_not_found_404.json");
    const notFound = await getProfile(cfg, { identifier: "gone-person" });
    expect(notFound.ok).toBe(false);
    if (!notFound.ok) {
      expect(notFound.error.disposition).toBe("terminate");
      expect(notFound.error.reason).toBe("sequence:unreachable");
    }
  });
});

describe("secrets never appear in logs", () => {
  test("no secret is ever logged", async () => {
    const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => {});

    fake.enqueue("invite_422_blocked_recipient.json");
    const result = await sendInvitation(cfg, { userId: "ACoAABproviderId1234567" });
    expect(result.ok).toBe(false);

    for (const spy of [logSpy, warnSpy, errorSpy]) {
      for (const call of spy.mock.calls) {
        for (const arg of call) {
          expect(String(arg)).not.toContain(cfg.apiKey);
        }
      }
    }

    logSpy.mockRestore();
    warnSpy.mockRestore();
    errorSpy.mockRestore();
  });
});

describe("createHostedAuthLink", () => {
  // Pinned wire shape from the one live call WPU3b's probe made (run
  // 2026-09-18, fixtures/unipile/live/hosted_accounts_link_created.json,
  // sanitised). Kept inline as a synthetic fixture rather than a new file
  // under fixtures/unipile/ so the 36-fixture count (asserted by this file
  // AND by errors.test.ts, which this task may not edit) never has to move.
  const hostedAuthTable: FixtureTable = {
    ...RAW_FIXTURES,
    "synthetic/hosted_accounts_link_created.json": {
      status: 201,
      headers: {},
      body: { object: "HostedAuthUrl", url: "https://account.unipile.com/test-bearer-token-do-not-log" },
      _source: "test-only",
    },
  };

  test("posts the documented body shape and returns the pinned response shape", async () => {
    const hostedFake = new FakeUnipile(hostedAuthTable);
    vi.stubGlobal("fetch", hostedFake.fetch);

    hostedFake.enqueue("hosted_accounts_link_created.json");
    const result = await createHostedAuthLink(cfg, {
      providers: ["LINKEDIN"],
      expiresOn: "2026-09-25T00:00:00.000Z",
      successRedirectUrl: "https://gtm-ingest.vercel.app/",
      proxyCountry: "ae",
    });

    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.data.object).toBe("HostedAuthUrl");
      expect(result.data.url).toBe("https://account.unipile.com/test-bearer-token-do-not-log");
    }

    expect(hostedFake.calls).toHaveLength(1);
    const call = hostedFake.calls[0];
    expect(call.url).toBe(`${cfg.baseUrl}${API_PREFIX}/hosted/accounts/link`);
    expect(call.method).toBe("POST");
    expect(call.body).toMatchObject({
      type: "create",
      providers: ["LINKEDIN"],
      api_url: cfg.baseUrl,
      expiresOn: "2026-09-25T00:00:00.000Z",
      success_redirect_url: "https://gtm-ingest.vercel.app/",
      config: { linkedin: { auto_proxy_config: { country: "ae" } } },
    });
  });

  test("omits config entirely when no proxyCountry is given", async () => {
    const hostedFake = new FakeUnipile(hostedAuthTable);
    vi.stubGlobal("fetch", hostedFake.fetch);

    hostedFake.enqueue("hosted_accounts_link_created.json");
    await createHostedAuthLink(cfg, {
      providers: ["LINKEDIN"],
      expiresOn: "2026-09-25T00:00:00.000Z",
      successRedirectUrl: "https://gtm-ingest.vercel.app/",
    });

    expect(hostedFake.calls[0].body).not.toHaveProperty("config");
  });

  test("the returned url is never logged", async () => {
    const hostedFake = new FakeUnipile(hostedAuthTable);
    vi.stubGlobal("fetch", hostedFake.fetch);
    const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => {});

    hostedFake.enqueue("hosted_accounts_link_created.json");
    const result = await createHostedAuthLink(cfg, {
      providers: ["LINKEDIN"],
      expiresOn: "2026-09-25T00:00:00.000Z",
      successRedirectUrl: "https://gtm-ingest.vercel.app/",
    });
    expect(result.ok).toBe(true);
    const secretUrl = result.ok ? result.data.url : "";
    expect(secretUrl).toBeTruthy();

    for (const spy of [logSpy, warnSpy, errorSpy]) {
      for (const call of spy.mock.calls) {
        for (const arg of call) {
          expect(String(arg)).not.toContain(secretUrl);
        }
      }
    }

    logSpy.mockRestore();
    warnSpy.mockRestore();
    errorSpy.mockRestore();
  });

  test("a malformed 2xx body (missing url) fails instead of throwing", async () => {
    const malformedHostedTable: FixtureTable = {
      ...RAW_FIXTURES,
      "synthetic/hosted_link_missing_url.json": {
        status: 201,
        headers: {},
        body: { object: "HostedAuthUrl" },
        _source: "test-only",
      },
    };
    const hostedFake = new FakeUnipile(malformedHostedTable);
    vi.stubGlobal("fetch", hostedFake.fetch);

    hostedFake.enqueue("hosted_link_missing_url.json");
    const result = await createHostedAuthLink(cfg, {
      providers: ["LINKEDIN"],
      expiresOn: "2026-09-25T00:00:00.000Z",
      successRedirectUrl: "https://gtm-ingest.vercel.app/",
    });
    expect(result.ok).toBe(false);
  });
});

describe("/chats never validates account_id; /accounts/{id} does (the reconciler pitfall)", () => {
  // WPU3b live probe (run 2026-09-18): a bogus account_id on GET /chats still
  // resolves 200 with an ordinary empty page — no validation error — while the
  // exact same bogus id on GET /accounts/{id} 404s with a proper RFC 7807 body.
  // This is the pitfall documented on `listChats` itself: an empty chats page
  // is NOT proof a seat has zero conversations, because it is indistinguishable
  // from "this account_id was never real to begin with". Presence has to come
  // from `getAccount`, never be inferred from `listChats` alone.
  const pitfallTable: FixtureTable = {
    ...RAW_FIXTURES,
    "synthetic/chats_empty_unknown_account.json": {
      status: 200,
      headers: {},
      body: { object: "ChatList", items: [], cursor: null },
      _source: "test-only",
    },
    "synthetic/account_not_found.json": {
      status: 404,
      headers: {},
      body: {
        status: 404,
        type: "errors/resource_not_found",
        title: "Resource not found.",
        detail: "The requested resource were not found.\nAccount not found",
      },
      _source: "test-only",
    },
  };

  test("listChats resolves 200/empty for a nonexistent account_id; getAccount 404s for the same id", async () => {
    const pitfallFake = new FakeUnipile(pitfallTable);
    vi.stubGlobal("fetch", pitfallFake.fetch);
    const bogusCfg: UnipileConfig = { ...cfg, accountId: "bogus_id" };

    pitfallFake.enqueue("chats_empty_unknown_account.json");
    const chats = await listChats(bogusCfg, {});
    expect(chats.ok).toBe(true);
    if (chats.ok) {
      expect(chats.data.items).toEqual([]);
    }

    pitfallFake.enqueue("account_not_found.json");
    const account = await getAccount(bogusCfg, { accountId: "bogus_id" });
    expect(account.ok).toBe(false);
    if (!account.ok) {
      // errors/resource_not_found -> terminate/sequence:unreachable
      // (UNIPILE_TYPE_TABLE); account_read is a READ category, and the
      // read-collapse rule only touches needs_human/retry_once, so
      // "terminate" passes through unchanged here too.
      expect(account.error.disposition).toBe("terminate");
    }
  });
});

describe("fixture ownership", () => {
  test("every fixture this file owns is referenced", () => {
    const owned = [...FIXTURE_OWNERSHIP.unipile].sort();
    const other = [...FIXTURE_OWNERSHIP.errors].sort();

    for (const name of owned) {
      expect(usedFixturesAcrossFile.has(name), `fixture "${name}" is owned by unipile.test.ts but was never used`).toBe(true);
    }

    const union = [...new Set([...owned, ...other])].sort();
    expect(union).toEqual(GLOBBED_BASENAMES);

    const intersection = owned.filter((name) => other.includes(name));
    expect(intersection).toEqual([]);
  });
});
