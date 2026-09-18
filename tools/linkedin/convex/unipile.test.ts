/// <reference types="vite/client" />
//
// convex/unipile.test.ts — WPU3c-U2's own tests for the fourteen-method v1 transport.
//
// FakeUnipile and FIXTURE_OWNERSHIP are a sibling unit's file (`./fakeUnipile`, U1's);
// this file touches nothing in it except those two exports (plus whatever helper
// methods U1's v1 recut adds to the same class — `assertNoSecret` below). Fixtures
// live under `../fixtures/unipile/fake/` (U1's, also never edited here) — NOT the
// legacy top-level `../fixtures/unipile/*.json` path the pre-v1 version of this file
// used, which stays untouched as evidence of the v2-era suite.
//
// KNOWN OPEN DEPENDENCY (see this unit's result for the full write-up): at the time
// this file was written, `../fixtures/unipile/fake/` does not exist yet and
// `fakeUnipile.ts` has not been re-cut for v1 (its `extractBody` only captures a
// JSON-string request body, never a `FormData` one, and it exports no
// `assertNoSecret`). Every test below is written against the CONTRACT this unit's
// spec describes for those two things, so it becomes runnable the moment U1 lands —
// but it cannot pass yet, and running it today fails at the fixture glob / missing
// method, not on anything in `unipile.ts` itself (`unipile.ts` typechecks cleanly on
// its own, verified separately with `tsc --noEmit`).
//
// `FakeUnipile.calls[].headers` are lowercased by its own `headersToRecord`, so every
// header assertion below reads a lowercase key even though `unipile.ts` itself sends
// "X-API-KEY" and "User-Agent" in their documented casing.

import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import {
  API_PREFIX,
  createHostedAuthLink,
  createWebhook,
  getAccount,
  getProfile,
  isFromUs,
  listAccounts,
  listChatMessages,
  listChats,
  listRelations,
  listSentInvitations,
  listWebhooks,
  normalizeBaseUrl,
  seatPresenceOf,
  sendInvitation,
  sendMessage,
  startChat,
  withdrawInvitation,
  type Message,
  type UnipileAccount,
  type UnipileConfig,
} from "./unipile";
import { FakeUnipile, FIXTURE_OWNERSHIP, type FixtureTable } from "./fakeUnipile";
import { WEBHOOK_SECRET_HEADER } from "./http";

// NOTE the path is `../fixtures/unipile/fake/`, ONE LEVEL from `convex/`, not the
// legacy top-level `../fixtures/unipile/*.json` the pre-v1 suite globbed. A bad glob
// path resolves silently to `{}` — the coverage test at the bottom of this file is
// what catches that if it ever regresses.
const RAW_FIXTURES = import.meta.glob("../fixtures/unipile/fake/*.json", {
  eager: true,
  import: "default",
}) as FixtureTable;

function basenameOf(rawPath: string): string {
  return rawPath.split("/").pop() ?? rawPath;
}

const GLOBBED_BASENAMES = Object.keys(RAW_FIXTURES).map(basenameOf).sort();

// Derived from a bare DSN through the normaliser, not hardcoded with the scheme
// already spliced on — a hardcoded `https://…` baseUrl here would make the
// double-scheme bug invisible to the whole suite (round-two review finding, WPU3b
// run 2026-09-18's contract_diffs).
const cfg: UnipileConfig = {
  baseUrl: normalizeBaseUrl("api64.unipile.com:19404"),
  apiKey: "test-secret-do-not-log-me",
  accountId: "acct-1",
};

let fake: FakeUnipile;

// Every test below gets its own top-level `fake` (so a per-test `fake.calls` length
// assertion means what it says), but "every fixture this file owns is referenced by
// the end of the file" is a whole-file property. This accumulates `usedFixtures`
// across every test's own fake instance (including the ad-hoc `FakeUnipile`s some
// tests construct directly) so that one property can be checked without making
// `fake.calls` mean something different in every other test.
const usedFixturesAcrossFile = new Set<string>();

function track(f: FakeUnipile): void {
  for (const name of f.usedFixtures) usedFixturesAcrossFile.add(name);
}

beforeEach(() => {
  fake = new FakeUnipile(RAW_FIXTURES);
  vi.stubGlobal("fetch", fake.fetch);
});

afterEach(() => {
  track(fake);
  vi.unstubAllGlobals();
});

// ---------------------------------------------------------------------------
// normalizeBaseUrl — unchanged behaviour, still load-bearing on v1.
// ---------------------------------------------------------------------------

describe("normalizeBaseUrl never doubles the scheme", () => {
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

// ---------------------------------------------------------------------------
// The full route sweep: v1 path/query/body shape, account_id placement, host/path
// checks. Self-contained (a synthetic table, not the fake/ glob) so this contract
// test is provable independent of U1's fixture set — only the fixture-specific
// tests further down need the glob to be populated.
// ---------------------------------------------------------------------------

describe("v1 wire shape: every route, account_id placement", () => {
  const chatId = "chat-1";
  const providerId = "ACoAABproviderId1234567";
  const identifier = "some-identifier";

  const SWEEP_TABLE: FixtureTable = {
    "sweep/profile.json": {
      status: 200,
      headers: {},
      body: {
        object: "UserProfile",
        provider: "LINKEDIN",
        provider_id: providerId,
        public_identifier: identifier,
        member_urn: "urn:li:member:1",
        first_name: "A",
        last_name: "B",
        network_distance: "SECOND_DEGREE",
        is_relationship: false,
        is_self: false,
      },
      _source: "test-only",
    },
    "sweep/invite_ok.json": {
      status: 201,
      headers: {},
      body: { object: "UserInvitationSent", invitation_id: "inv-1" },
      _source: "test-only",
    },
    "sweep/withdraw_ok.json": {
      status: 200,
      headers: {},
      body: { object: "InvitationCanceled" },
      _source: "test-only",
    },
    "sweep/invitations_sent.json": {
      status: 200,
      headers: {},
      body: { object: "InvitationList", items: [], cursor: null },
      _source: "test-only",
    },
    "sweep/relations.json": {
      status: 200,
      headers: {},
      body: { object: "UserRelationsList", items: [], cursor: null },
      _source: "test-only",
    },
    "sweep/start_chat.json": {
      status: 201,
      headers: {},
      body: { object: "ChatStarted", chat_id: chatId, message_id: "msg-1" },
      _source: "test-only",
    },
    "sweep/send_message.json": {
      status: 201,
      headers: {},
      body: { object: "MessageSent", message_id: "msg-2" },
      _source: "test-only",
    },
    "sweep/chats.json": {
      status: 200,
      headers: {},
      body: { object: "ChatList", items: [], cursor: null },
      _source: "test-only",
    },
    "sweep/chat_messages.json": {
      status: 200,
      headers: {},
      body: { object: "MessageList", items: [], cursor: null },
      _source: "test-only",
    },
    "sweep/account.json": {
      status: 200,
      headers: {},
      body: {
        object: "Account",
        id: cfg.accountId,
        name: "n",
        type: "LINKEDIN",
        created_at: "2026-09-18T00:00:00.000Z",
        sources: [{ id: "s1", status: "OK" }],
        groups: [],
        connection_params: {},
      },
      _source: "test-only",
    },
    "sweep/accounts_list.json": {
      status: 200,
      headers: {},
      body: { object: "AccountList", items: [], cursor: null, total_count: 0, status_counts: {} },
      _source: "test-only",
    },
    "sweep/hosted_link.json": {
      status: 201,
      headers: {},
      body: { object: "HostedAuthUrl", url: "https://account.unipile.com/secret-token-do-not-log" },
      _source: "test-only",
    },
    "sweep/webhooks_list.json": {
      status: 200,
      headers: {},
      body: { object: "WebhookList", items: [], cursor: null },
      _source: "test-only",
    },
    "sweep/webhook_created.json": {
      status: 201,
      headers: {},
      body: { id: "wh-1", request_url: "https://x/hook", source: "messaging" },
      _source: "test-only",
    },
  };

  test("every method builds the documented v1 URL, and account_id is never a path segment", async () => {
    const sweep = new FakeUnipile(SWEEP_TABLE);
    vi.stubGlobal("fetch", sweep.fetch);

    sweep.enqueue("profile.json");
    await getProfile(cfg, { identifier });

    sweep.enqueue("invite_ok.json");
    await sendInvitation(cfg, { userId: providerId });

    sweep.enqueue("withdraw_ok.json");
    await withdrawInvitation(cfg, { requestId: "req-1" });

    sweep.enqueue("invitations_sent.json");
    await listSentInvitations(cfg, {});

    sweep.enqueue("relations.json");
    await listRelations(cfg, {});

    sweep.enqueue("start_chat.json");
    await startChat(cfg, { userIds: [providerId], text: "hi" });

    sweep.enqueue("send_message.json");
    await sendMessage(cfg, { chatId, text: "hi" });

    sweep.enqueue("chats.json");
    await listChats(cfg, {});

    sweep.enqueue("chat_messages.json");
    await listChatMessages(cfg, { chatId });

    // A DIFFERENT id than cfg.accountId on purpose: getAccount's own `args.accountId`
    // is legitimately a path segment (the one admin-style route this file documents
    // as an exception), so reusing cfg.accountId here would make the "cfg.accountId
    // is never a path segment" assertion below trivially collide with a call it was
    // never meant to police.
    sweep.enqueue("account.json");
    await getAccount(cfg, { accountId: "some-other-inspected-account" });

    sweep.enqueue("accounts_list.json");
    await listAccounts(cfg, {});

    sweep.enqueue("hosted_link.json");
    await createHostedAuthLink(cfg, {
      providers: ["LINKEDIN"],
      expiresOn: "2026-09-25T00:00:00.000Z",
      successRedirectUrl: "https://gtm-ingest.vercel.app/",
    });

    sweep.enqueue("webhooks_list.json");
    await listWebhooks(cfg, {});

    sweep.enqueue("webhook_created.json");
    await createWebhook(cfg, { requestUrl: "https://x/hook", source: "messaging" });

    expect(sweep.calls).toHaveLength(14);

    const [
      profileCall,
      inviteCall,
      withdrawCall,
      sentCall,
      relationsCall,
      startChatCall,
      sendMessageCall,
      chatsCall,
      chatMessagesCall,
      accountCall,
      accountsListCall,
      hostedCall,
      webhooksListCall,
      webhookCreateCall,
    ] = sweep.calls;

    // 1 & 2: every URL starts https://…/api/v1/; never the v2 host; never /api/v2/;
    // account_id never a bare path segment on ANY call.
    for (const call of sweep.calls) {
      const parsed = new URL(call.url);
      expect(call.url.startsWith("https://")).toBe(true);
      expect(parsed.pathname.startsWith(`${API_PREFIX}/`)).toBe(true);
      expect(parsed.host).not.toBe("api.unipile.com");
      expect(parsed.pathname).not.toContain("/api/v2/");
      const segments = parsed.pathname.split("/").filter(Boolean);
      expect(segments).not.toContain(cfg.accountId);
    }

    // 3: account_id is a QUERY param on every GET and the one DELETE...
    for (const call of [profileCall, sentCall, relationsCall, chatsCall]) {
      expect(new URL(call.url).searchParams.get("account_id")).toBe(cfg.accountId);
      expect(call.method).toBe("GET");
    }
    expect(new URL(withdrawCall.url).searchParams.get("account_id")).toBe(cfg.accountId);
    expect(withdrawCall.method).toBe("DELETE");

    // ...a BODY field on POST /users/invite and POST /chats (JSON and multipart
    // respectively — FakeUnipile's `extractBody` must parse a FormData body the
    // same way it parses a JSON one for these two assertions to hold; see this
    // file's header comment)...
    expect(inviteCall.body).toMatchObject({ account_id: cfg.accountId });
    // `fakeUnipile.ts`'s `extractBody` normalises every multipart field to
    // `string[]` (one element per repeated part) — even a single-value field like
    // `account_id` comes back `["acct-1"]`, never the bare string.
    expect(startChatCall.body).toMatchObject({ account_id: [cfg.accountId] });
    expect((startChatCall.body as Record<string, unknown>).attendees_ids).toEqual([providerId]);

    // ...and ABSENT from POST /chats/{id}/messages and GET /chats/{id}/messages
    // (the chat id already names the account on both).
    expect(sendMessageCall.body).not.toHaveProperty("account_id");
    expect(new URL(chatMessagesCall.url).searchParams.has("account_id")).toBe(false);

    // Method sanity on the remaining writes/reads.
    expect(inviteCall.method).toBe("POST");
    expect(startChatCall.method).toBe("POST");
    expect(sendMessageCall.method).toBe("POST");
    expect(accountCall.method).toBe("GET");
    expect(accountsListCall.method).toBe("GET");
    expect(hostedCall.method).toBe("POST");
    expect(webhooksListCall.method).toBe("GET");
    expect(webhookCreateCall.method).toBe("POST");

    // Headers: X-API-KEY, accept, a real User-Agent on every call.
    for (const call of sweep.calls) {
      expect(call.headers["x-api-key"]).toBe(cfg.apiKey);
      expect(call.headers["accept"]).toBe("application/json");
      expect(call.headers["user-agent"]).toBeTruthy();
    }

    track(sweep);
  });
});

// ---------------------------------------------------------------------------
// getProfile: the probe-parity test (file header point 4a).
// ---------------------------------------------------------------------------

describe("getProfile sends notify unconditionally", () => {
  test("notify defaults to false when the caller omits it, and forwards true when given", async () => {
    const t: FixtureTable = {
      "x/profile.json": {
        status: 200,
        headers: {},
        body: {
          object: "UserProfile",
          provider: "LINKEDIN",
          provider_id: "p1",
          public_identifier: "p1",
          member_urn: "urn:1",
          first_name: "A",
          last_name: "B",
          network_distance: "SECOND_DEGREE",
          is_relationship: false,
          is_self: false,
        },
        _source: "test-only",
      },
    };
    const f = new FakeUnipile(t);
    vi.stubGlobal("fetch", f.fetch);

    f.enqueue("profile.json");
    await getProfile(cfg, { identifier: "someone" });
    expect(new URL(f.calls[0].url).searchParams.get("notify")).toBe("false");

    f.enqueue("profile.json");
    await getProfile(cfg, { identifier: "someone", notify: true });
    expect(new URL(f.calls[1].url).searchParams.get("notify")).toBe("true");
  });
});

// ---------------------------------------------------------------------------
// sendInvitation: message omission and the usage log (evidence: real fixtures
// rebuilt into fake/ under the same basenames).
// ---------------------------------------------------------------------------

describe("sendInvitation", () => {
  test("omits message when absent or empty; a 201 with no usage leaves usagePercent null and logs nothing (evidence: invite_ok_no_note.json)", async () => {
    const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});

    fake.enqueue("invite_ok_no_note.json");
    const noArg = await sendInvitation(cfg, { userId: "ACoAABproviderId1234567" });
    expect(fake.calls[0].body).not.toHaveProperty("message");
    expect(noArg.ok).toBe(true);
    if (noArg.ok) expect(noArg.usagePercent).toBeNull();

    fake.enqueue("invite_ok_no_note.json");
    await sendInvitation(cfg, { userId: "ACoAABproviderId1234567", message: "" });
    expect(fake.calls[1].body).not.toHaveProperty("message");

    fake.enqueue("invite_ok_with_note.json");
    await sendInvitation(cfg, { userId: "ACoAABproviderId1234567", message: "hello there" });
    expect(fake.calls[2].body).toMatchObject({ message: "hello there" });

    expect(logSpy).not.toHaveBeenCalled();
    logSpy.mockRestore();
  });
});

// ---------------------------------------------------------------------------
// startChat: multipart body, the null-id-is-valid rule, the group-chat guard, and
// the real 422 classification.
// ---------------------------------------------------------------------------

describe("startChat", () => {
  // OPEN ISSUE (see this unit's result): `fixtures/unipile/fake/` changed shape
  // three times while this file was being written (U1's package landed, then
  // republished twice more) and, as of the version this file is synced to, does
  // NOT carry a "successful start-chat with populated ids" fixture under either
  // `start_chat_ok.json` or any other name, even though `real/start_chat_ok.json`
  // (a genuine 201 `ChatStarted` from run 30) exists as evidence. Built inline
  // from that exact real body rather than left untested.
  test("a 201 with populated ids succeeds (shape: real/start_chat_ok.json)", async () => {
    const t: FixtureTable = {
      "x/start_chat_ok.json": {
        status: 201,
        headers: {},
        body: { object: "ChatStarted", chat_id: "XQloSh8rVhGK2A7q8aKbbQ", message_id: "4uI3AapHUeyY1Sbh5Rn_Jw" },
        _source: "test-only",
      },
    };
    const f = new FakeUnipile(t);
    vi.stubGlobal("fetch", f.fetch);

    f.enqueue("start_chat_ok.json");
    const result = await startChat(cfg, { userIds: ["ACoAABproviderId1234567"], text: "hi" });
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(typeof result.data.chatId).toBe("string");
      expect(typeof result.data.messageId).toBe("string");
    }
    expect(f.calls[0].method).toBe("POST");
  });

  test("a 201 with chat_id/message_id both null is ok:true with null data, NOT a malformed-body failure", async () => {
    const t: FixtureTable = {
      "x/start_chat_null_ids.json": {
        status: 201,
        headers: {},
        body: { object: "ChatStarted", chat_id: null, message_id: null },
        _source: "test-only",
      },
    };
    const f = new FakeUnipile(t);
    vi.stubGlobal("fetch", f.fetch);

    f.enqueue("start_chat_null_ids.json");
    const result = await startChat(cfg, { userIds: ["ACoAABproviderId1234567"], text: "hi" });
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.data.chatId).toBeNull();
      expect(result.data.messageId).toBeNull();
    }
  });

  test("a 201 missing the chat_id field entirely IS a malformed-body failure", async () => {
    const t: FixtureTable = {
      "x/start_chat_missing_field.json": {
        status: 201,
        headers: {},
        body: { object: "ChatStarted", message_id: "m1" },
        _source: "test-only",
      },
    };
    const f = new FakeUnipile(t);
    vi.stubGlobal("fetch", f.fetch);

    f.enqueue("start_chat_missing_field.json");
    const result = await startChat(cfg, { userIds: ["ACoAABproviderId1234567"], text: "hi" });
    expect(result.ok).toBe(false);
  });

  test("refuses more than one recipient locally, without a network call", async () => {
    const result = await startChat(cfg, { userIds: ["a", "b"], text: "hi" });
    expect(result.ok).toBe(false);
    expect(fake.calls).toHaveLength(0);
    if (!result.ok) {
      // A caller-side argument mistake halts the campaign for a human to look at
      // the caller — it must NEVER read as "this lead is unreachable"
      // (terminate/sequence:unreachable), which would permanently stop a real,
      // reachable person over a fill bug.
      expect(result.error.disposition).toBe("halt_campaign");
      expect(result.error.reason).toBe("send:rejected");
    }
  });

  test("the real 422 (start_chat_ok_422.json) classifies to errors/no_connection_with_recipient", async () => {
    fake.enqueue("start_chat_ok_422.json");
    const result = await startChat(cfg, { userIds: ["ACoAABproviderId1234567"], text: "hi" });
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.error.code).toBe("not_connected");
      expect(result.error.disposition).toBe("transition");
      expect(result.error.transitionTo).toBe("invite_sent");
      expect(result.error.httpStatus).toBe(422);
    }
  });
});

describe("sendMessage", () => {
  // Same gap as startChat above: `real/send_message_ok.json` exists but the
  // synced `fake/` snapshot carries no copy. Built inline from the exact real
  // body.
  test("a 201 succeeds (shape: real/send_message_ok.json)", async () => {
    const t: FixtureTable = {
      "x/send_message_ok.json": {
        status: 201,
        headers: {},
        body: { object: "MessageSent", message_id: "-EBf0SRvXEKCNLL8UApe1g" },
        _source: "test-only",
      },
    };
    const f = new FakeUnipile(t);
    vi.stubGlobal("fetch", f.fetch);

    f.enqueue("send_message_ok.json");
    const result = await sendMessage(cfg, { chatId: "chat-1", text: "hi" });
    expect(result.ok).toBe(true);
    if (result.ok) expect(typeof result.data.messageId).toBe("string");
  });
});

// ---------------------------------------------------------------------------
// Local guards.
// ---------------------------------------------------------------------------

describe("local guards", () => {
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

// ---------------------------------------------------------------------------
// list routes: {object, items, cursor} envelope, string cursor, and the
// totalCount/statusCounts-only-on-listAccounts rule.
// ---------------------------------------------------------------------------

describe("list routes parse {object, items, cursor}; the cursor is carried through as a string", () => {
  test("listRelations", async () => {
    fake.enqueue("relations_page.json");
    const result = await listRelations(cfg, {});
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.data.totalCount).toBeNull();
      expect(result.data.statusCounts).toBeNull();
      for (const item of result.data.items) {
        expect(typeof item.member_id).toBe("string");
        expect(typeof item.member_urn).toBe("string");
        expect(typeof item.connection_urn).toBe("string");
        expect(typeof item.created_at).toBe("number");
      }
    }
  });

  test("listSentInvitations carries the string cursor through", async () => {
    fake.enqueue("invitations_sent_page.json");
    const first = await listSentInvitations(cfg, {});
    expect(first.ok).toBe(true);
    if (first.ok) {
      expect(typeof first.data.cursor).toBe("string");
      for (const item of first.data.items) {
        expect(typeof item.invited_user_id).toBe("string");
        expect(typeof item.invited_user_public_id).toBe("string");
        expect(typeof item.parsed_datetime).toBe("string");
        expect(typeof item.date).toBe("string");
      }
    }

    fake.enqueue("invitations_sent_page_after.json");
    const second = await listSentInvitations(cfg, {
      cursor: first.ok ? (first.data.cursor ?? undefined) : undefined,
    });
    expect(second.ok).toBe(true);
    if (second.ok) {
      for (const item of second.data.items) {
        expect(typeof item.invited_user_id).toBe("string");
      }
    }
  });

  test("listChats", async () => {
    fake.enqueue("chats_list.json");
    const result = await listChats(cfg, {});
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.data.totalCount).toBeNull();
      expect(result.data.statusCounts).toBeNull();
    }
  });

  test("chat_messages_page.json's cursor: null becomes null", async () => {
    fake.enqueue("chat_messages_page.json");
    const result = await listChatMessages(cfg, { chatId: "XQloSh8rVhGK2A7q8aKbbQ" });
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.data.cursor).toBeNull();
      for (const message of result.data.items) {
        expect(typeof message.is_sender).toBe("number");
      }
    }
  });

  test("totalCount/statusCounts are non-null only for listAccounts", async () => {
    fake.enqueue("relations_page.json");
    const relations = await listRelations(cfg, {});
    expect(relations.ok).toBe(true);
    if (relations.ok) {
      expect(relations.data.totalCount).toBeNull();
      expect(relations.data.statusCounts).toBeNull();
    }

    fake.enqueue("accounts_list.json");
    const accounts = await listAccounts(cfg, {});
    expect(accounts.ok).toBe(true);
    if (accounts.ok) {
      expect(accounts.data.totalCount).not.toBeNull();
      expect(accounts.data.statusCounts).not.toBeNull();
    }
  });

  test("listAccounts carries a non-null cursor and its counts through a mid-list page (accounts_list_cursor.json)", async () => {
    fake.enqueue("accounts_list_cursor.json");
    const page = await listAccounts(cfg, { limit: 2 });
    expect(page.ok).toBe(true);
    if (page.ok) {
      expect(page.data.items).toHaveLength(2);
      expect(typeof page.data.cursor).toBe("string");
      expect(page.data.totalCount).toBe(5);
      expect(page.data.statusCounts).toEqual({ OK: 5, CONNECTING: 0, CREDENTIALS: 0, STOPPED: 0 });
    }
    expect(new URL(fake.calls[0].url).searchParams.get("limit")).toBe("2");
  });
});

// ---------------------------------------------------------------------------
// isFromUs: the int-not-bool contract.
// ---------------------------------------------------------------------------

describe("isFromUs", () => {
  const base = {
    object: "Message" as const,
    id: "m1",
    chat_id: "c1",
    account_id: "a1",
    message_type: "MESSAGE" as const,
    seen: 0,
    delivered: 1,
    hidden: 0,
    deleted: 0,
    edited: 0,
    is_event: 0,
  };

  test("true for is_sender: 1, false for is_sender: 0", () => {
    expect(isFromUs({ ...base, is_sender: 1 })).toBe(true);
    expect(isFromUs({ ...base, is_sender: 0 })).toBe(false);
  });

  test("is_sender is typed as an int, never a boolean — this must not compile", () => {
    // @ts-expect-error — Message.is_sender is `number` (0 | 1 on the wire) on v1,
    // never `boolean`. If this line ever stops erroring, the type has regressed to
    // the v2 shape and `tsc --noEmit` fails on the now-unused directive.
    const bad: Message["is_sender"] = true;
    void bad;
  });
});

// ---------------------------------------------------------------------------
// seatPresenceOf: the sources[] -> single presence mapping.
// ---------------------------------------------------------------------------

describe("seatPresenceOf", () => {
  test("account_get.json and its post-write recheck account_get_after.json both map to running", async () => {
    fake.enqueue("account_get.json");
    const before = await getAccount(cfg, { accountId: cfg.accountId });
    expect(before.ok).toBe(true);
    if (before.ok) expect(seatPresenceOf(before.data)).toBe("running");

    fake.enqueue("account_get_after.json");
    const after = await getAccount(cfg, { accountId: cfg.accountId });
    expect(after.ok).toBe(true);
    if (after.ok) expect(seatPresenceOf(after.data)).toBe("running");
  });

  // OPEN GAP (see this unit's result): the synced `fake/` snapshot carries only
  // ONE account-health shape — `account_get.json`/`account_get_after.json`, both
  // `sources: [{status: "OK"}]` (the throwaway seat was healthy for the whole of
  // WPU3b) — never an ERROR/CREDENTIALS/PERMISSIONS/STOPPED/CONNECTING source.
  // `fixtures/unipile/fake/` was observed to change shape three times while this
  // file was written, at one point briefly carrying `account_source_*.json`
  // fixtures for exactly this; that version was not the one this file ended up
  // synced to. The other four presence values are exercised as pure-function
  // checks on hand-built `UnipileAccount` values below so this contract is
  // proven regardless of which fixture set is live when this file runs.
  test("errored / credentials / stopped / connecting (pure-function checks; no fixture for these states in the synced snapshot)", () => {
    const mk = (status: UnipileAccount["sources"][number]["status"]): UnipileAccount => ({
      object: "Account",
      id: "a1",
      name: "n",
      type: "LINKEDIN",
      created_at: "2026-09-18T00:00:00.000Z",
      sources: [{ id: "s1", status }],
      groups: [],
      connection_params: {},
    });
    expect(seatPresenceOf(mk("ERROR"))).toBe("errored");
    expect(seatPresenceOf(mk("CREDENTIALS"))).toBe("credentials");
    expect(seatPresenceOf(mk("PERMISSIONS"))).toBe("credentials");
    expect(seatPresenceOf(mk("STOPPED"))).toBe("stopped");
    expect(seatPresenceOf(mk("CONNECTING"))).toBe("connecting");
  });

  test("an empty sources array is unknown (pure-function check, no fixture required)", () => {
    const account: UnipileAccount = {
      object: "Account",
      id: "a1",
      name: "n",
      type: "LINKEDIN",
      created_at: "2026-09-18T00:00:00.000Z",
      sources: [],
      groups: [],
      connection_params: {},
    };
    expect(seatPresenceOf(account)).toBe("unknown");
  });

  test("precedence: ERROR beats everything else present at once", () => {
    const account: UnipileAccount = {
      object: "Account",
      id: "a1",
      name: "n",
      type: "LINKEDIN",
      created_at: "2026-09-18T00:00:00.000Z",
      sources: [
        { id: "s1", status: "OK" },
        { id: "s2", status: "CONNECTING" },
        { id: "s3", status: "ERROR" },
      ],
      groups: [],
      connection_params: {},
    };
    expect(seatPresenceOf(account)).toBe("errored");
  });
});

// ---------------------------------------------------------------------------
// chats_list_404: a bare Nest 404 body must classify without throwing and must
// never resolve to an errors/* row (it carries no RFC 7807 `type` at all).
// ---------------------------------------------------------------------------

describe("chats_list_404.json classifies without throwing and matches no errors/* row", () => {
  test("a bare {message, error, statusCode} Nest body is not an RFC 7807 type", async () => {
    fake.enqueue("chats_list_404.json");
    const result = await listChats(cfg, {});
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.error.providerType === null || !result.error.providerType.startsWith("errors/")).toBe(
        true,
      );
    }
  });
});

// ---------------------------------------------------------------------------
// Behaviour carried over unchanged from the v2 suite: never throws, never
// retries, network-error classification, malformed-2xx-body guards, the
// malformed-list-page guard, the /chats-vs-/accounts pitfall, and
// createHostedAuthLink (unchanged across the v1 cut).
// ---------------------------------------------------------------------------

describe("never throws, never retries", () => {
  test("the transport never throws and never retries", async () => {
    const t: FixtureTable = {
      "x/server_error.json": {
        status: 500,
        headers: {},
        body: { status: 500, type: "provider/internal_server_error", title: "x", detail: "x" },
        _source: "test-only",
      },
      "x/rate_limited.json": {
        status: 429,
        headers: {},
        body: { status: 429, type: "api/too_many_requests", title: "x", detail: "x" },
        _source: "test-only",
      },
    };
    const f = new FakeUnipile(t);
    vi.stubGlobal("fetch", f.fetch);

    f.enqueue("server_error.json");
    const r500 = await sendMessage(cfg, { chatId: "chat-1", text: "hi" });
    expect(r500.ok).toBe(false);
    expect(f.calls).toHaveLength(1);

    f.enqueue("rate_limited.json");
    const r429 = await sendMessage(cfg, { chatId: "chat-1", text: "hi" });
    expect(r429.ok).toBe(false);
    expect(f.calls).toHaveLength(2);

    f.throwNext(new TypeError("getaddrinfo ENOTFOUND api64.unipile.com"));
    const rNetwork = await getProfile(cfg, { identifier: "unreachable-host" });
    expect(rNetwork.ok).toBe(false);
    expect(f.calls).toHaveLength(3);
  });
});

describe("network-error classification", () => {
  test("a pre-connect network failure is retry_once; a post-write drop is not", async () => {
    fake.throwNext(new TypeError("getaddrinfo ENOTFOUND api64.unipile.com"));
    const preConnect = await sendMessage(cfg, { chatId: "chat-1", text: "hi" });
    expect(preConnect.ok).toBe(false);
    if (!preConnect.ok) expect(preConnect.error.disposition).toBe("retry_once");

    fake.throwNext(new TypeError("terminated"));
    const postWrite = await sendMessage(cfg, { chatId: "chat-1", text: "hi" });
    expect(postWrite.ok).toBe(false);
    if (!postWrite.ok) {
      expect(postWrite.error.disposition).toBe("needs_human");
      expect(postWrite.error.delivered).toBe("unknown");
    }
  });
});

describe("a 2xx with a missing or malformed body never throws", () => {
  const malformedTable: FixtureTable = {
    "x/null_body_ok.json": { status: 200, headers: {}, body: null, _source: "test-only" },
  };

  test("sendInvitation, startChat and sendMessage fail instead of throwing", async () => {
    const f = new FakeUnipile(malformedTable);
    vi.stubGlobal("fetch", f.fetch);

    f.enqueue("null_body_ok.json");
    const invite = await sendInvitation(cfg, { userId: "ACoAABproviderId1234567" });
    expect(invite.ok).toBe(false);

    f.enqueue("null_body_ok.json");
    const chat = await startChat(cfg, { userIds: ["ACoAABproviderId1234567"], text: "hi" });
    expect(chat.ok).toBe(false);

    f.enqueue("null_body_ok.json");
    const message = await sendMessage(cfg, { chatId: "chat-1", text: "hi" });
    expect(message.ok).toBe(false);
  });

  test("getProfile and getAccount fail instead of throwing on a null body", async () => {
    const f = new FakeUnipile(malformedTable);
    vi.stubGlobal("fetch", f.fetch);

    f.enqueue("null_body_ok.json");
    const profile = await getProfile(cfg, { identifier: "someone" });
    expect(profile.ok).toBe(false);
    if (!profile.ok) {
      expect(profile.error.disposition).toBe("defer");
      expect(profile.error.delivered).toBe("no");
    }

    f.enqueue("null_body_ok.json");
    const account = await getAccount(cfg, { accountId: cfg.accountId });
    expect(account.ok).toBe(false);
  });

  test("getProfile fails instead of throwing on a non-JSON 2xx body", async () => {
    const t: FixtureTable = {
      "x/non_json_ok.json": { status: 200, headers: {}, body: "not-json-<html>", _source: "test-only" },
    };
    const f = new FakeUnipile(t);
    vi.stubGlobal("fetch", f.fetch);

    f.enqueue("non_json_ok.json");
    const profile = await getProfile(cfg, { identifier: "someone" });
    expect(profile.ok).toBe(false);
    if (!profile.ok) expect(profile.error.disposition).toBe("defer");
  });
});

describe("a malformed or wrongly-shaped list page is an error, never a silent empty page", () => {
  test("a null body on a list route fails instead of paging as empty", async () => {
    const t: FixtureTable = {
      "x/null_body_ok.json": { status: 200, headers: {}, body: null, _source: "test-only" },
    };
    const f = new FakeUnipile(t);
    vi.stubGlobal("fetch", f.fetch);

    f.enqueue("null_body_ok.json");
    const page = await listSentInvitations(cfg, {});
    expect(page.ok).toBe(false);
    if (!page.ok) {
      expect(page.error.disposition).toBe("defer");
      expect(page.error.delivered).toBe("no");
    }
  });

  test("a wrongly-shaped envelope (no items array) fails instead of paging as empty", async () => {
    const t: FixtureTable = {
      "x/wrongly_shaped.json": {
        status: 200,
        headers: {},
        body: { data: [{ id: "should-not-be-silently-dropped" }], next_cursor: null },
        _source: "test-only",
      },
    };
    const f = new FakeUnipile(t);
    vi.stubGlobal("fetch", f.fetch);

    f.enqueue("wrongly_shaped.json");
    const page = await listRelations(cfg, {});
    expect(page.ok).toBe(false);
    if (!page.ok) expect(page.error.disposition).toBe("defer");
  });

  test("a genuinely empty final page (items: [], cursor: null) still succeeds", async () => {
    const t: FixtureTable = {
      "x/empty_final_page.json": {
        status: 200,
        headers: {},
        body: { object: "InvitationList", items: [], cursor: null },
        _source: "test-only",
      },
    };
    const f = new FakeUnipile(t);
    vi.stubGlobal("fetch", f.fetch);

    f.enqueue("empty_final_page.json");
    const page = await listSentInvitations(cfg, {});
    expect(page.ok).toBe(true);
    if (page.ok) {
      expect(page.data.items).toEqual([]);
      expect(page.data.cursor).toBeNull();
    }
  });
});

describe("/chats never validates account_id; /accounts/{id} does (the reconciler pitfall)", () => {
  test("listChats resolves 200/empty for a nonexistent account_id (chats_list_empty.json); getAccount 404s for the same id (account_not_found_404.json)", async () => {
    const bogusCfg: UnipileConfig = { ...cfg, accountId: "bogus_id" };

    fake.enqueue("chats_list_empty.json");
    const chats = await listChats(bogusCfg, {});
    expect(chats.ok).toBe(true);
    if (chats.ok) expect(chats.data.items).toEqual([]);

    fake.enqueue("account_not_found_404.json");
    const account = await getAccount(bogusCfg, { accountId: "bogus_id" });
    expect(account.ok).toBe(false);
    if (!account.ok) expect(account.error.disposition).toBe("terminate");
  });
});

describe("createHostedAuthLink (unchanged across the v1 cut, verified in part A)", () => {
  test("posts the documented body shape and returns the pinned response shape (evidence: hosted_accounts_link_created.json)", async () => {
    fake.enqueue("hosted_accounts_link_created.json");
    const result = await createHostedAuthLink(cfg, {
      providers: ["LINKEDIN"],
      expiresOn: "2026-09-25T00:00:00.000Z",
      successRedirectUrl: "https://gtm-ingest.vercel.app/",
      proxyCountry: "ae",
    });

    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.data.object).toBe("HostedAuthUrl");
      expect(result.data.url).toBe("https://account.unipile.com/<redacted-hosted-auth-token>");
    }

    expect(fake.calls).toHaveLength(1);
    const call = fake.calls[0];
    expect(call.url).toBe(`${cfg.baseUrl}${API_PREFIX}/hosted/accounts/link`);
    expect(call.method).toBe("POST");
    expect(call.body).toMatchObject({
      type: "create",
      providers: ["LINKEDIN"],
      api_url: cfg.baseUrl,
      config: { linkedin: { auto_proxy_config: { country: "ae" } } },
    });
  });

  test("omits config entirely when no proxyCountry is given", async () => {
    fake.enqueue("hosted_accounts_link_created.json");
    await createHostedAuthLink(cfg, {
      providers: ["LINKEDIN"],
      expiresOn: "2026-09-25T00:00:00.000Z",
      successRedirectUrl: "https://gtm-ingest.vercel.app/",
    });

    expect(fake.calls[0].body).not.toHaveProperty("config");
  });

  test("a malformed 2xx body (missing url) fails instead of throwing", async () => {
    const t: FixtureTable = {
      "x/hosted_link_missing_url.json": {
        status: 201,
        headers: {},
        body: { object: "HostedAuthUrl" },
        _source: "test-only",
      },
    };
    const f = new FakeUnipile(t);
    vi.stubGlobal("fetch", f.fetch);

    f.enqueue("hosted_link_missing_url.json");
    const result = await createHostedAuthLink(cfg, {
      providers: ["LINKEDIN"],
      expiresOn: "2026-09-25T00:00:00.000Z",
      successRedirectUrl: "https://gtm-ingest.vercel.app/",
    });
    expect(result.ok).toBe(false);
  });
});

describe("createWebhook / listWebhooks", () => {
  test("listWebhooks parses an empty page (evidence: webhooks_list.json)", async () => {
    fake.enqueue("webhooks_list.json");
    const list = await listWebhooks(cfg, {});
    expect(list.ok).toBe(true);
    if (list.ok) expect(list.data.items).toEqual([]);
  });

  test("listWebhooks parses a populated page (evidence: webhooks_list_populated.json)", async () => {
    fake.enqueue("webhooks_list_populated.json");
    const list = await listWebhooks(cfg, {});
    expect(list.ok).toBe(true);
    if (list.ok) {
      expect(list.data.items).toHaveLength(1);
      expect(list.data.items[0].source).toBe("messaging");
      expect(list.data.items[0].request_url).toBeTruthy();
    }
  });

  test("createWebhook posts snake_cased fields, never logs headers, and reads only {object, webhook_id} back (evidence: webhook_created.json)", async () => {
    const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => {});

    fake.enqueue("webhook_created.json");
    const created = await createWebhook(cfg, {
      requestUrl: "https://ingress.example/hook",
      source: "messaging",
      headers: [{ key: "X-Nairon-Secret", value: "shared-secret-do-not-log" }],
    });
    expect(created.ok).toBe(true);
    if (created.ok) {
      expect(created.data.object).toBe("WebhookCreated");
      expect(typeof created.data.webhook_id).toBe("string");
      // createWebhook does NOT get back the full webhook object — request_url,
      // source, headers etc. are never on the response body.
      expect((created.data as Record<string, unknown>).request_url).toBeUndefined();
    }
    expect(fake.calls[0].body).toMatchObject({
      request_url: "https://ingress.example/hook",
      source: "messaging",
      headers: [{ key: "X-Nairon-Secret", value: "shared-secret-do-not-log" }],
    });

    for (const spy of [logSpy, warnSpy, errorSpy]) {
      for (const call of spy.mock.calls) {
        for (const arg of call) {
          expect(String(arg)).not.toContain("shared-secret-do-not-log");
        }
      }
    }
    logSpy.mockRestore();
    warnSpy.mockRestore();
    errorSpy.mockRestore();
  });

  // Guards the "the two halves silently drift apart" risk directly: nothing in
  // this codebase's production paths calls `createWebhook` yet (an open gap,
  // recorded in http.ts's file header and the webhooks README, outside this
  // unit's allowed files to close) — but the moment something does, it MUST
  // register the same header name `http.ts` verifies deliveries against.
  // `headersToRecord` lowercases every key it captures, so the comparison
  // below is case-insensitive on purpose: it is asserting the two constants
  // name the same header, not asserting a byte-identical casing convention.
  test("a webhook registered with WEBHOOK_SECRET_HEADER round-trips the same key http.ts verifies (evidence: webhook_created.json)", async () => {
    fake.enqueue("webhook_created.json");
    await createWebhook(cfg, {
      requestUrl: "https://ingress.example/hook",
      source: "messaging",
      headers: [{ key: WEBHOOK_SECRET_HEADER, value: "shared-secret-do-not-log" }],
    });
    const sentHeaders = (fake.calls[0].body as Record<string, unknown>).headers as Array<{
      key: string;
      value: string;
    }>;
    expect(sentHeaders).toHaveLength(1);
    expect(sentHeaders[0].key.toLowerCase()).toBe(WEBHOOK_SECRET_HEADER.toLowerCase());
  });
});

// ---------------------------------------------------------------------------
// Secrets never leak: the api key across a full method sweep, and a hosted-auth
// url. `assertNoSecret` is U1's addition to `fakeUnipile.ts` for the v1 recut —
// see this file's header comment on the open dependency.
// ---------------------------------------------------------------------------

describe("no secret ever appears on the wire or in logs", () => {
  // NOTE on this unit's spec vs. what U1 actually shipped: the spec text calling for
  // `fake.assertNoSecret(cfg.apiKey)` cannot be satisfied literally — `assertNoSecret`
  // (fakeUnipile.ts, U1's) matches a secret against every recorded call's headers AND
  // body, and `cfg.apiKey` legitimately rides in the `X-API-KEY` header of EVERY call
  // this file makes. Calling it with `cfg.apiKey` after any real call therefore always
  // throws — which is exactly what `assertNoSecret`'s own doc comment says it is NOT
  // for ("never for cfg.apiKey itself... asserting that would fail on every single
  // call and prove nothing"). This test follows that documented contract: it checks
  // `hostedAuthUrl` with `assertNoSecret` (a value that should never legitimately
  // appear anywhere), and checks `cfg.apiKey` non-leakage the way the pre-v1 suite
  // always did — scanning console output, not `fetch` call history.
  test("hostedAuthUrl never appears on the wire (assertNoSecret); cfg.apiKey never appears in logs", async () => {
    const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});

    fake.enqueue("invite_ok_no_note.json");
    await sendInvitation(cfg, { userId: "ACoAABproviderId1234567" });

    fake.enqueue("relations_page.json");
    await listRelations(cfg, {});

    fake.enqueue("account_get.json");
    await getAccount(cfg, { accountId: cfg.accountId });

    const hostedTable: FixtureTable = {
      "x/hosted.json": {
        status: 201,
        headers: {},
        body: { object: "HostedAuthUrl", url: "https://account.unipile.com/bearer-secret-token" },
        _source: "test-only",
      },
    };
    const hostedFake = new FakeUnipile(hostedTable);
    vi.stubGlobal("fetch", hostedFake.fetch);
    hostedFake.enqueue("hosted.json");
    const hosted = await createHostedAuthLink(cfg, {
      providers: ["LINKEDIN"],
      expiresOn: "2026-09-25T00:00:00.000Z",
      successRedirectUrl: "https://gtm-ingest.vercel.app/",
    });
    expect(hosted.ok).toBe(true);
    const hostedAuthUrl = hosted.ok ? hosted.data.url : "";
    expect(hostedAuthUrl).toBeTruthy();

    hostedFake.assertNoSecret(hostedAuthUrl);

    for (const call of logSpy.mock.calls) {
      for (const arg of call) {
        expect(String(arg)).not.toContain(cfg.apiKey);
        expect(String(arg)).not.toContain(hostedAuthUrl);
      }
    }
    logSpy.mockRestore();
  });
});

// ---------------------------------------------------------------------------
// Remaining real-fixture coverage: profile fields, the usage-log crossing, empty
// pages on every list route, an inbound message, and a real withdraw.
// ---------------------------------------------------------------------------

describe("profile reads carry the v1 fields (evidence: profile_recipient_a.json, profile_recipient_b.json)", () => {
  test("member_urn, provider_id and network_distance are all present", async () => {
    fake.enqueue("profile_recipient_a.json");
    const a = await getProfile(cfg, { identifier: "iyadbugaighis" });
    expect(a.ok).toBe(true);
    if (a.ok) {
      expect(typeof a.data.provider_id).toBe("string");
      expect(typeof a.data.member_urn).toBe("string");
      expect(typeof a.data.network_distance).toBe("string");
      expect(typeof a.data.is_self).toBe("boolean");
    }

    fake.enqueue("profile_recipient_b.json");
    const b = await getProfile(cfg, { identifier: "lukaeric" });
    expect(b.ok).toBe(true);
    if (b.ok) expect(typeof b.data.member_urn).toBe("string");
  });
});

describe("sendInvitation usage crossing (evidence: invite_ok_with_usage.json)", () => {
  test("a 201 that DOES carry usage logs the crossing, redacted", async () => {
    const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});

    fake.enqueue("invite_ok_with_usage.json");
    const result = await sendInvitation(cfg, { userId: "ACoAABproviderId1234567" });
    expect(result.ok).toBe(true);
    if (result.ok) expect(result.usagePercent).toBe(90);
    expect(logSpy).toHaveBeenCalledTimes(1);
    expect(String(logSpy.mock.calls[0][0])).not.toContain(cfg.apiKey);

    logSpy.mockRestore();
  });
});

describe("withdrawInvitation (evidence: withdraw_invitation_ok.json)", () => {
  test("a 200 InvitationCanceled body maps to {withdrawn: true}", async () => {
    fake.enqueue("withdraw_invitation_ok.json");
    const result = await withdrawInvitation(cfg, { requestId: "req-1" });
    expect(result.ok).toBe(true);
    if (result.ok) expect(result.data.withdrawn).toBe(true);
    expect(fake.calls[0].method).toBe("DELETE");
    expect(new URL(fake.calls[0].url).searchParams.get("account_id")).toBe(cfg.accountId);
  });
});

describe("a genuinely empty page on every list route still succeeds (real *_empty.json fixtures)", () => {
  test("accounts_list_empty.json", async () => {
    fake.enqueue("accounts_list_empty.json");
    const result = await listAccounts(cfg, {});
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.data.items).toEqual([]);
      expect(result.data.totalCount).toBe(0);
    }
  });

  test("invitations_sent_page_empty.json", async () => {
    fake.enqueue("invitations_sent_page_empty.json");
    const result = await listSentInvitations(cfg, {});
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.data.items).toEqual([]);
      expect(result.data.cursor).toBeNull();
    }
  });

  test("relations_page_empty.json", async () => {
    fake.enqueue("relations_page_empty.json");
    const result = await listRelations(cfg, {});
    expect(result.ok).toBe(true);
    if (result.ok) expect(result.data.items).toEqual([]);
  });
});

describe("an inbound message (evidence: chat_messages_page_received.json)", () => {
  test("is_sender: 0 reads as isFromUs === false", async () => {
    fake.enqueue("chat_messages_page_received.json");
    const result = await listChatMessages(cfg, { chatId: "some-chat" });
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.data.items).toHaveLength(1);
      expect(result.data.items[0].is_sender).toBe(0);
      expect(isFromUs(result.data.items[0])).toBe(false);
    }
  });
});

// ---------------------------------------------------------------------------
// Fixture ownership — proves this file references every fixture it owns, and
// that the two sibling suites (errors.test.ts, this file) partition the fake/
// directory with no gap and no overlap.
// ---------------------------------------------------------------------------

describe("fixture ownership", () => {
  test("every fixture this file owns is referenced, and the two suites partition fake/", () => {
    const owned = [...FIXTURE_OWNERSHIP.unipile].sort();
    const other = [...FIXTURE_OWNERSHIP.errors].sort();

    for (const name of owned) {
      expect(
        usedFixturesAcrossFile.has(name),
        `fixture "${name}" is owned by unipile.test.ts but was never used`,
      ).toBe(true);
    }

    const union = [...new Set([...owned, ...other])].sort();
    expect(union).toEqual(GLOBBED_BASENAMES);

    const intersection = owned.filter((name) => other.includes(name));
    expect(intersection).toEqual([]);
  });
});
