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
    {"kind": "rewrite_card", "y_email", "title"?, "apply"}  from `referrals rewrite-card`
    {"kind": "followups", "apply": bool}       EventBridge (weekdays 13:00 UTC) / `reply_agent followups`
    {"kind": "digest", "apply": bool}          EventBridge (daily 07:00 UTC) / `reply_agent digest`
                                                (the chase, 2026-10-09)
    {"kind": "chase", "apply": bool, "as_of"?} from `reply_agent chase --apply [--as-of D]`
                                                (`as_of` honoured only when DEV_FIXTURES=1: dev)
    {"kind": "objection_stats"}                from `reply_agent objection-stats`
    {"kind": "rebuild_parents", "apply", "days"}  from `reply_agent rebuild-parents`
    {"kind": "reactions", "apply": bool}       from `reply_agent reactions` (status reactions backfill)
    {"kind": "add_followup", "lead", "campaign_id", "date", "apply"}  from `reply_agent add-followup`
    {"kind": "health"}                         from `reply_agent health` (read-only)
    {"kind": "edits", "days": int}             from `reply_agent edits` (Luka's saved draft edits, read-only)
    {"kind": "kill", "lead", "not_real", "apply"}  from `reply_agent kill` (2026-10-27)
    {"kind": "jev_corrections"}                from `reply_agent jev-corrections` (read-only)
    {"kind": "refresh_digest"}                 re-check today's digest message (also runs on every resolving click)
    {"kind": "outreach_copy"}                  read-only: the exported Outreach Copy this Lambda loads
                                                (lead magnets, 2026-10-26)
    {"kind": "magnet_draft", "lead", "apply"}  from `reply_agent magnet-draft` (a delivery draft now);
                                                "op": "delivered" from `magnet-delivered`,
                                                "op": "supersede" from `magnet-check
                                                --supersede-delivery-drafts --apply` (RA-4b)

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
import uuid
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

from ingest import dev_fixtures, reply_agent

# Code failures -> Better Stack (2026-10-19). observe.py sits at the zip root;
# a local import of this file finds it under tools/.
try:
    import observe
except ImportError:
    from tools import observe

BUCKET = os.environ.get("INGEST_BUCKET", "")
s3 = boto3.client("s3")
lam = boto3.client("lambda")

# Call-prep's phone-find kick-off (Luka, 2026-10-24): one async invoke of
# gtm-ingest's EXISTING phone-find job (lambda_handler.run_phone_find_job,
# the same shape the mobile-number button's /phone/find route already
# builds) rather than a second copy of phone_find.py's Apify/treg/Exa
# clients in this Lambda's own code path — this Lambda's zip already ships
# `finder`/`research` beside `ingest` (same zip as gtm-ingest), but running
# the waterfall in-process here would add the vendor calls' own latency
# (worst case: two Apify runs plus two treg calls, each with its own
# timeout) to a turn that has already posted its Slack thread and Attio
# task; invoking gtm-ingest async keeps that entirely off this turn's
# clock. Needs `lambda:InvokeFunction` on gtm-ingest's ARN, granted to
# `gtm-reply-agent-role` in deploy.sh.
PHONE_FIND_FUNCTION = os.environ.get("PHONE_FIND_FUNCTION", "gtm-ingest")


def _trigger_phone_find(record_id, email, linkedin_url, full_name) -> None:
    lam.invoke(FunctionName=PHONE_FIND_FUNCTION, InvocationType="Event", Payload=json.dumps({
        "job": uuid.uuid4().hex[:12], "kind": "phone_find", "record_id": record_id,
        "email": email, "linkedin_url": linkedin_url, "full_name": full_name,
    }).encode())


reply_agent.PHONE_FIND_TRIGGER = _trigger_phone_find


class S3Store(reply_agent.ConditionalStore):
    """`get`/`put` of small JSON documents. A missing key is None; any other
    error raises, so the agent never mistakes an outage for "no thread yet"
    (which would reopen threads and reset the auto-send cap). The role
    needs `s3:ListBucket` on its prefix for S3 to answer a missing key with
    404 rather than 403.

    Writes are conditional (concurrency, 2026-10-09; `reply_agent.put_state`
    re-reads and re-applies on a 412): `IfNoneMatch='*'` on a create,
    `IfMatch=<etag>` on an update. botocore without those parameters
    (before ~1.35.70) sends the same two headers through a `before-call`
    hook. If S3 refuses the condition itself (501), writes go plain, last
    writer wins as before, logged once as `kind=state_unconditional`."""

    def __init__(self, bucket: str, client=None) -> None:
        super().__init__()
        self.bucket = bucket
        self.client = client or s3
        members = self.client.meta.service_model.operation_model("PutObject").input_shape.members
        self.native = "IfMatch" in members and "IfNoneMatch" in members

    def _read(self, key: str) -> tuple:
        try:
            obj = self.client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code")
            status = e.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in ("NoSuchKey", "404") or status == 404:
                return None, None
            raise
        return json.loads(obj["Body"].read() or b"null"), obj.get("ETag")

    def get_text(self, key: str) -> str | None:
        """The raw UTF-8 body (the outreach copy YAML, the dev overlay): None
        for a missing key, any other error raised, the same rule as `_read`.
        Never JSON-parsed (lead magnets, 2026-10-26)."""
        try:
            obj = self.client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code")
            status = e.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in ("NoSuchKey", "404") or status == 404:
                return None
            raise
        return (obj["Body"].read() or b"").decode("utf-8")

    def _write(self, key: str, value: dict, *, if_match: str | None = None,
               if_none_match: bool = False) -> str | None:
        put = {"Bucket": self.bucket, "Key": key, "Body": json.dumps(value, default=str).encode(),
               "ContentType": "application/json"}
        cond = {}
        if self.conditional and if_match:
            cond = {"IfMatch": if_match}
        elif self.conditional and if_none_match:
            cond = {"IfNoneMatch": "*"}
        try:
            out = self._put(put, cond)
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code")
            status = e.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if cond and (code in ("PreconditionFailed", "ConditionalRequestConflict")
                         or status in (409, 412) or ("IfMatch" in cond and status == 404)):
                raise reply_agent.StateConflict(key, value, code or str(status)) from None
            if not cond or not (code == "NotImplemented" or status == 501):
                raise
            self.conditional = False
            print("fastreply " + json.dumps({"kind": "state_unconditional", "error": code}), flush=True)
            out = self._put(put, {})
        return out.get("ETag")

    def _put(self, put: dict, cond: dict) -> dict:
        if not cond or self.native:
            return self.client.put_object(**put, **cond)
        header = {"IfMatch": "If-Match", "IfNoneMatch": "If-None-Match"}
        headers = {header[k]: v for k, v in cond.items()}

        def add(params, **_):
            params["headers"].update(headers)

        events = self.client.meta.events
        events.register("before-call.s3.PutObject", add, unique_id="reply-state-condition")
        try:
            return self.client.put_object(**put)
        finally:
            events.unregister("before-call.s3.PutObject", unique_id="reply-state-condition")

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


def _overlay_text(key: str) -> str | None:
    """The dev fixture overlay `s3://$INGEST_BUCKET/<DEV_FIXTURES_OVERLAY_KEY>`
    (the e2e seeds `sales_campaigns render-test --apply` writes), as text.
    `dev_fixtures` reads it only when that variable is set (the dev reply
    Lambda alone)."""
    return S3Store(BUCKET).get_text(key)


dev_fixtures.OVERLAY_READER = _overlay_text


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
        # EventBridge weekdays 13:00 UTC ({"apply": true}), or `reply_agent followups`:
        # the chase since 2026-10-09 (a promised date is its touch 1).
        return agent.followups(apply=bool(event.get("apply")))
    if kind == "digest":
        # EventBridge daily 07:00 UTC ({"apply": true}), or `reply_agent digest`.
        return agent.digest(apply=bool(event.get("apply")))
    if kind == "chase":
        # `reply_agent chase --apply`: the same run as the weekday rule.
        if event.get("as_of"):
            # `--as-of D` (lead magnets): the run as of D, 13:00 UTC. The dev
            # Lambda only (DEV_FIXTURES=1); anywhere else it is refused.
            if os.environ.get("DEV_FIXTURES") != "1":
                return {"ok": False, "action": "chase", "error": "as_of is honoured only in dev (DEV_FIXTURES=1)"}
            try:
                moment = datetime.fromisoformat(str(event["as_of"])[:10]).replace(hour=13, tzinfo=timezone.utc)
            except ValueError:
                return {"ok": False, "action": "chase", "error": "as_of is not a date (YYYY-MM-DD)"}
            agent.now = lambda: moment
        return agent.chase(apply=bool(event.get("apply")))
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
    if kind == "booking":
        # Cal.com webhook (api/cal-webhook.ts): a booking, reschedule or cancellation (2026-10-19).
        return agent.handle_booking(event.get("body") or {})
    if kind == "refresh_digest":
        # Re-check today's digest message and strike off what is resolved (2026-10-15).
        return agent.refresh_digest()
    if kind == "edits":
        # `reply_agent edits`: every Slack Edit Luka saved (2026-10-13), for review in bulk.
        return {"ok": True, "edits": agent.list_edits(days=int(event.get("days") or 30))}
    if kind == "kill":
        # `reply_agent kill --lead [--not-real] [--apply]` (2026-10-27): the Kill button by hand.
        return agent.kill_thread(None, "luka (cli)", email=str(event.get("lead") or ""),
                                 not_real=bool(event.get("not_real")), apply=bool(event.get("apply")))
    if kind == "jev_corrections":
        # `reply_agent jev-corrections`: every Not a real reply (read-only).
        return {"ok": True, "corrections": agent.jev_corrections()}
    if kind == "rewrite_card":
        # `referrals rewrite-card --y EMAIL [--title T] [--apply]`: a pending card's email
        # written again under today's rules (problem first, 2026-10-12), updated in place.
        return agent.rewrite_card(str(event.get("y_email") or ""), apply=bool(event.get("apply")),
                                  title=event.get("title"))
    if kind == "refresh_cards":
        # `referrals refresh-cards [--apply]`: the title lookup again for pending cards.
        return agent.refresh_cards(apply=bool(event.get("apply")))
    if kind == "rebuild_cards":
        # `referrals rebuild-cards [--apply]`: old pending referral cards -> compact.
        return agent.rebuild_cards(apply=bool(event.get("apply")))
    if kind == "category":
        # `reply_agent backfill-categories --apply`: one lead's Smartlead category.
        return agent.handle_category(event.get("event") or {})
    if kind == "outreach_copy":
        # Read-only probe (lead magnets, 2026-10-26): the exported Outreach Copy
        # this Lambda loads now, `{ok, key, version, live_pairs, ...}`.
        return agent.outreach_copy_probe()
    if kind == "magnet_draft":
        # Lead magnets (RA-4b): a lead's delivery draft now (`magnet-draft`), a
        # manual delivery (`magnet-delivered`), or the hard rollback's first
        # step (`magnet-check --supersede-delivery-drafts --apply`).
        op, apply = event.get("op") or "draft", bool(event.get("apply"))
        if op == "supersede":
            return agent.supersede_delivery_drafts(apply=apply)
        if op == "delivered":
            return agent.magnet_mark_delivered(str(event.get("lead") or ""), by=str(event.get("by") or "manual"),
                                               apply=apply)
        if op == "draft":
            return agent.magnet_draft(str(event.get("lead") or ""), apply=apply)
        return {"ok": False, "error": f"unknown magnet_draft op {op!r}"}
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
        observe.report(e, tool="gtm-reply-agent", kind=(event or {}).get("kind"))
        return {"ok": False, "action": "crashed", "error": type(e).__name__}
    finally:
        if guard is not None:
            guard.cancel()
