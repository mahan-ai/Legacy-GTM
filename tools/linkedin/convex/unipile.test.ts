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
  getAccount,
  getProfile,
  listAccounts,
  listChatMessages,
  listChats,
  listRelations,
  listSentInvitations,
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

const cfg: UnipileConfig = {
  baseUrl: "https://api64.unipile.com:19404",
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
  // unreadable body (null), a non-JSON body (raw string), or a v1-shaped
  // `{ items, cursor }` envelope (v2 uses `data`/`next_cursor`) ALL came back
  // `ok: true` with zero items and a null cursor — indistinguishable from a
  // genuinely empty final page. PRD §5.5 treats absence from
  // `relation-requests?type=sent` as evidence an invitation was sent and
  // accepted; a malformed page silently reading as "everything resolved" would
  // clear the withdrawal sweep's targets right along with it (review F6:
  // "incomplete invitation snapshots are unknown, not disappearance").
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

  test("the v1 items/cursor envelope on a v2 deployment fails instead of paging as empty", async () => {
    const v1ShapedTable: FixtureTable = {
      ...RAW_FIXTURES,
      "synthetic/v1_shaped_page.json": {
        status: 200,
        headers: {},
        // The v1 envelope (note 03 lines 377-378) — no `data` array at all, so
        // the old `result.data?.data ?? []` read this as a genuinely empty page.
        body: { items: [{ id: "should-not-be-silently-dropped" }], cursor: null },
        _source: "test-only",
      },
    };
    const v1Fake = new FakeUnipile(v1ShapedTable);
    vi.stubGlobal("fetch", v1Fake.fetch);

    v1Fake.enqueue("v1_shaped_page.json");
    const page = await listRelations(cfg, {});
    expect(page.ok).toBe(false);
    if (!page.ok) {
      expect(page.error.disposition).toBe("defer");
    }
  });

  test("a genuinely empty final page (data: [], next_cursor: null) still succeeds", async () => {
    const emptyPageTable: FixtureTable = {
      ...RAW_FIXTURES,
      "synthetic/empty_final_page.json": {
        status: 200,
        headers: {},
        body: { data: [], next_cursor: null },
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
