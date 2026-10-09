"""
The reply-agent Lambda (fast reply, 2026-10-08). A thin shim: S3 state and
the env-built `reply_agent.Agent`, nothing else.

    {"kind": "reply", "event": {...}}          from the ingest Lambda's
                                                `events.REPLY_HANDOFF`
    {"kind": "redraft", "event": {...}}        from `reply_agent replay --redraft [--objection]`
                                                (sync; its own kind so an older Lambda refuses it
                                                instead of reading it as a second no)
    {"kind": "slack_action", "payload": {...}} from Vercel /api/slack-action
                                                after the Slack signature check
    {"kind": "referral", "event": {...}}       from `referrals backfill --apply`
    {"kind": "category", "event": {...}}       from `reply_agent backfill-categories --apply`
    {"kind": "rebuild_cards", "apply": bool}   from `referrals rebuild-cards`
    {"kind": "refresh_cards", "apply": bool}   from `referrals refresh-cards`
    {"kind": "followups", "apply": bool}       EventBridge (weekdays 13:00 UTC) / `reply_agent followups`
    {"kind": "objection_stats"}                from `reply_agent objection-stats`
    {"kind": "rebuild_parents", "apply", "days"}  from `reply_agent rebuild-parents`
    {"kind": "reactions", "apply": bool}       from `reply_agent reactions` (status reactions backfill)
    {"kind": "add_followup", "lead", "campaign_id", "date", "apply"}  from `reply_agent add-followup`
    {"kind": "health"}                         from `reply_agent health` (read-only)

Every invocation runs inside a `reply_agent.CrashGuard` (failure-alerts,
2026-10-09): an exception that escapes, or the run still going 20 s before
the 300 s limit, posts "⚠️ Fast reply crashed for <lead>: <reason>" in
#alerts (the lead's thread when it has one).

Both arrive as async invokes. Deploy it with retries off (deploy-dev.sh sets
MaximumRetryAttempts 0): a reply that sends email is handled at most once,
and the agent posts its own failures into Slack instead of retrying.

Ships in the same zip as `lambda_handler.py`, with `reply_context/` (copied
from `context/reply-agent/`) beside the `ingest` package.
"""
from __future__ import annotations

import json
import os

import boto3
from botocore.exceptions import ClientError

from ingest import reply_agent

BUCKET = os.environ.get("INGEST_BUCKET", "")
s3 = boto3.client("s3")


class S3Store:
    """`get`/`put` of small JSON documents. A missing key is None; any other
    error raises, so the agent never mistakes an outage for "no thread yet"
    (which would reopen threads and reset the auto-send cap). The role
    needs `s3:ListBucket` on its prefix for S3 to answer a missing key with
    404 rather than 403."""

    def __init__(self, bucket: str, client=None) -> None:
        self.bucket = bucket
        self.client = client or s3

    def get(self, key: str) -> dict | None:
        try:
            obj = self.client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code")
            status = e.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in ("NoSuchKey", "404") or status == 404:
                return None
            raise
        return json.loads(obj["Body"].read() or b"null")

    def put(self, key: str, value: dict) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key,
                               Body=json.dumps(value, default=str).encode(),
                               ContentType="application/json")

    def list(self, prefix: str) -> list[str]:
        keys, token = [], None
        while True:
            kwargs = {"Bucket": self.bucket, "Prefix": prefix}
            if token:
                kwargs["ContinuationToken"] = token
            page = self.client.list_objects_v2(**kwargs)
            keys += [o["Key"] for o in page.get("Contents") or []]
            if not page.get("IsTruncated"):
                return sorted(keys)
            token = page.get("NextContinuationToken")


def _handle(event: dict, context) -> dict:
    agent = reply_agent.Agent.from_env(S3Store(BUCKET))
    kind = (event or {}).get("kind")
    if kind == "reply":
        return reply_agent.handle_reply(event.get("event") or {}, agent)
    if kind == "redraft":
        # `replay --redraft [--objection] [--apply]`: a new draft for an unsent thread draft.
        return agent.handle_redraft({**(event.get("event") or {}), "redraft": True})
    if kind == "slack_action":
        return reply_agent.handle_action(event.get("payload") or {}, agent)
    if kind == "referral":
        # `referrals backfill --apply`: the referral flow alone for a past reply.
        return agent.handle_referral(event.get("event") or {})
    if kind == "followups":
        # EventBridge weekdays 13:00 UTC ({"apply": true}), or `reply_agent followups`.
        return agent.followups(apply=bool(event.get("apply")))
    if kind == "add_followup":
        # `reply_agent add-followup`: a promise made outside the agent.
        return agent.add_followup(event.get("lead"), event.get("campaign_id"), event.get("date"),
                                  apply=bool(event.get("apply")))
    if kind == "rebuild_parents":
        return agent.rebuild_parents(apply=bool(event.get("apply")), days=int(event.get("days") or 7))
    if kind == "reactions":
        # `reply_agent reactions [--apply]`: ✅/🟠/⚪ on every thread and referral parent.
        return agent.backfill_reactions(apply=bool(event.get("apply")))
    if kind == "objection_stats":
        # `reply_agent objection-stats`: drafted / sent / re-engaged / rate.
        return agent.objection_stats()
    if kind == "health":
        # `reply_agent health`: last fastreply log, open drafts, errors in 24 h.
        return agent.health(read_logs=_read_own_logs)
    if kind == "refresh_cards":
        # `referrals refresh-cards [--apply]`: the title lookup again for pending cards.
        return agent.refresh_cards(apply=bool(event.get("apply")))
    if kind == "rebuild_cards":
        # `referrals rebuild-cards [--apply]`: old pending referral cards -> compact.
        return agent.rebuild_cards(apply=bool(event.get("apply")))
    if kind == "category":
        # `reply_agent backfill-categories --apply`: one lead's Smartlead category.
        return agent.handle_category(event.get("event") or {})
    print(f"reply agent: unknown kind {kind!r}")
    return {"ok": False, "error": f"unknown kind {kind!r}"}


# ── failure alerts and health (2026-10-09) ─────────────────────────────────

HEALTH_MAX_PAGES = 20


def _read_own_logs(since_ms: int) -> list[tuple[int, str]]:
    """This Lambda's own `fastreply` log lines since `since_ms`, for the
    `health` kind. Needs `logs:FilterLogEvents` on its own log group
    (deploy.sh / deploy-dev.sh grant it); without it `health` reports the
    logs as unreadable and still counts the open drafts."""
    client = boto3.client("logs")
    group = f"/aws/lambda/{os.environ.get('AWS_LAMBDA_FUNCTION_NAME') or 'gtm-reply-agent'}"
    lines: list[tuple[int, str]] = []
    token = None
    for _ in range(HEALTH_MAX_PAGES):
        kwargs = {"logGroupName": group, "startTime": int(since_ms), "filterPattern": '"fastreply"'}
        if token:
            kwargs["nextToken"] = token
        page = client.filter_log_events(**kwargs)
        lines += [(int(e["timestamp"]), str(e.get("message") or "")) for e in page.get("events") or []]
        token = page.get("nextToken")
        if not token:
            break
    return lines


def handler(event: dict, context) -> dict:
    """The entry point: `_handle` inside a `CrashGuard`, so no crash is
    silent. A timeout kills the process with nothing to catch, so the
    guard's timer posts 20 s before the limit (the context's remaining
    time). A crash answers `{"ok": false, "action": "crashed"}`; async
    retries stay 0, so nothing is ever retried."""
    guard = remaining = None
    try:
        remaining = context.get_remaining_time_in_millis()
    except Exception:
        print("reply agent: no remaining time on the context, near-timeout alert off")
    try:
        guard = reply_agent.CrashGuard(reply_agent.Agent.from_env(S3Store(BUCKET)), event,
                                       remaining_ms=remaining)
    except Exception as e:
        print(f"reply agent: crash guard not armed ({type(e).__name__})")
    try:
        return _handle(event, context)
    except Exception as e:
        print(f"reply agent: {(event or {}).get('kind')!r} crashed ({type(e).__name__})")
        if guard is not None:
            guard.crashed(e)
        return {"ok": False, "action": "crashed", "error": type(e).__name__}
    finally:
        if guard is not None:
            guard.cancel()
