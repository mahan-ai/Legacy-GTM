"""
One Lambda, two modes.

  HTTP mode    invoked via the Function URL — fast paths only (presign a
               upload, start a job, read a report).
  Worker mode  invoked asynchronously by itself with {"job": ...} — runs the
               pipeline, which takes ~3 minutes and cannot live inside a
               request.

Two modes in one function rather than two functions because the worker needs the
exact same code and secrets as the API, and keeping them in one deployable means
they can't drift apart or be deployed at different versions.

State is S3 and nothing else — no queue, no database. A job is:

    uploads/<job>.csv     the file
    reports/<job>.json    status, then the finished report

`apply` defaults to false everywhere, including here.
"""
from __future__ import annotations

import json
import os
import time
import traceback
import urllib.parse
import uuid

import boto3
from botocore.exceptions import ClientError

from ingest.attio import Attio
from ingest.dispatch import Dispatcher
from ingest import provider as sending_provider
from ingest.events import handle as handle_event
from ingest import events as events_mod
from ingest.pipeline import run_pipeline

BUCKET = os.environ["INGEST_BUCKET"]
PASSWORD = os.environ["APP_PASSWORD"]
# Separate from APP_PASSWORD on purpose: a webhook URL is pasted into
# third-party dashboards and appears in their logs. Leaking it must not
# expose the dispatch API.
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "")
FUNCTION = os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "")
# The smartlead webhook route (below) also needs SMARTLEAD_WEBHOOK_SECRET
# (events.verify_webhook_request's signature check) in this Lambda's
# environment, and the dispatch path needs SMARTLEAD_API_KEY — same
# standing hazard already written up here and in tools/ingest/CLAUDE.md for
# SENDING_PROVIDER: deploy.sh's `aws lambda update-function-configuration
# --environment "$ENVVARS"` REPLACES the whole environment on every deploy,
# and $ENVVARS does not list either one, so a value set by hand on the
# Lambda survives only until the next deploy, which silently wipes it back
# to unset. Not fixed here — deploy.sh is outside this package's file list.
# Review fix (2026-09-15, high): the wipe itself is still not fixed (still
# deploy.sh's file), but its blast radius is now bounded — a missing
# SMARTLEAD_WEBHOOK_SECRET answers a Smartlead webhook 500 (retried), never
# the 401 a bad signature gets (permanent, never retried). Before this fix
# the wipe was silent AND permanent: every delivery from the moment of the
# next deploy was lost with nothing to distinguish it from a genuine bad
# signer. See `http()`'s webhook route, below.

s3 = boto3.client("s3")
lam = boto3.client("lambda")


class S3SeenStore:
    """Review fix (2026-09-15, high): the durable, cross-invocation half of
    `events.handle`'s duplicate guard — see that function's docstring.
    Every Lambda invocation builds its OWN `Ledger`, so the ledger's
    in-memory dedupe alone can never catch a real webhook retry (a separate
    invocation minutes later, per Smartlead's own documented retry
    schedule). This closes that gap with the one piece of state this
    Lambda already has — `BUCKET`, the same S3 bucket every job status
    already lives in (module docstring: "State is S3 and nothing else") —
    rather than standing up a new database for one boolean per delivery.

    One marker object per delivery id, under `webhook-seen/`, empty body:
    existence is the whole signal. `seen()`/`mark()` are two separate calls,
    not one atomic test-and-set (S3 has none, without object-versioning or
    conditional-write setup this pass does not add) — an acceptable gap
    given Smartlead's retries are always minutes apart in practice, never
    the same few-hundred-ms window a race would need.

    Review fix (2026-09-15, medium): DOES raise on a genuine failure —
    the opposite of what this docstring used to claim. `events.handle`'s
    own `try/except` around `.seen()`/`.mark()` (see its docstring) is
    the ONE place a store failure is caught, and it is what actually
    flags `events:seen_store_unreachable`; that flag was unreachable in
    production before this fix because these two methods swallowed every
    exception themselves (`except Exception: return False` / `except:
    pass`), so `events.handle` never saw one to catch. An S3 throttle or
    a broken bucket policy read as an ordinary "not yet seen" row every
    time — the exact silent double-apply the flag exists to surface,
    with nothing anywhere recording that the dedupe path was down.
    `seen()` still returns a plain `False` for the case that is NOT a
    failure — `head_object` 404, meaning this id has never been marked —
    so a normal cache miss is never confused with an outage.

    Review fix (2026-09-15, high): a 403/AccessDenied `head_object` is
    ALSO a plain miss, not a failure. `deploy.sh`'s Lambda role
    (`deploy/deploy.sh:67`) grants only `s3:GetObject`/`s3:PutObject` on
    `arn:aws:s3:::$BUCKET/*` — no `s3:ListBucket` on the bucket itself —
    and S3's documented behaviour without `ListBucket` is to answer a
    HEAD/GET of a key that does not exist with 403, not 404, precisely so
    a caller without list permission can't distinguish "denied" from
    "doesn't exist" by probing. That made this the NORMAL path in
    production, not a hypothetical: every first-time delivery's `seen()`
    raised, `events.handle` caught it as `store_unreachable`, and — before
    the `events.py` fix alongside this one — `.mark()` was then never
    called either, so the durable marker for that id was never written and
    the very next retry re-applied the event again. `events:seen_store_
    unreachable` was flagged on 100% of deliveries as a result, which also
    meant the flag could never surface an actual outage. Fixed here by
    treating `AccessDenied` (and a bare 403, since S3 does not always set
    the symbolic code) exactly like a 404 miss; `deploy.sh`'s IAM policy
    is outside this package's file list, so this fix does not depend on
    `s3:ListBucket` ever being added — both would work, only this one
    could be done from here.

    No lifecycle rule prunes these markers — `deploy.sh`/the bucket's own
    Terraform/console config is outside this package's file list. Flagged
    for Luka as an open issue: add an S3 lifecycle rule expiring
    `webhook-seen/*` after, say, 30 days (well past any real retry window)
    so this does not grow forever.
    """

    def __init__(self, bucket: str, client=None) -> None:
        self.bucket = bucket
        self.client = client or s3

    def _key(self, key: str) -> str:
        return f"webhook-seen/{urllib.parse.quote(key, safe='')}"

    def seen(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=self._key(key))
            return True
        except ClientError as e:
            error = e.response.get("Error", {})
            code = error.get("Code")
            status = e.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            # 404 is the ordinary miss. 403/AccessDenied is ALSO a miss here,
            # not a failure — see the class docstring: this Lambda's role has
            # no `s3:ListBucket`, and S3 answers a HEAD of a non-existent key
            # with 403 (not 404) whenever the caller lacks that permission.
            # Checking the numeric status too, not just the symbolic code,
            # because S3 does not always set `Code` to the string
            # "AccessDenied" for that response.
            if code in ("404", "AccessDenied") or status in (403, 404):
                return False
            raise

    def mark(self, key: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=self._key(key), Body=b"")


# One instance, reused across invocations that share a warm Lambda
# execution environment — cheap either way (just a bucket name + the
# already-constructed `s3` client), but no reason to rebuild it per request.
WEBHOOK_SEEN_STORE = S3SeenStore(BUCKET)

CORS = {
    "Access-Control-Allow-Origin": os.environ.get("ALLOWED_ORIGIN", "*"),
    "Access-Control-Allow-Headers": "content-type,x-auth",
    "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
}


def reply(status: int, body: dict) -> dict:
    return {"statusCode": status,
            "headers": {"content-type": "application/json", **CORS},
            "body": json.dumps(body)}


def put_status(job: str, payload: dict) -> None:
    s3.put_object(Bucket=BUCKET, Key=f"reports/{job}.json",
                  Body=json.dumps(payload).encode(),
                  ContentType="application/json")


def get_status(job: str) -> dict | None:
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=f"reports/{job}.json")
        return json.loads(obj["Body"].read())
    except s3.exceptions.NoSuchKey:
        return None


# ─────────────────────────────────────────────────────────────── worker mode

def run_job(job: str, apply: bool, filename: str) -> None:
    started = time.time()
    steps: list[str] = []

    def progress(msg: str) -> None:
        steps.append(msg)
        put_status(job, {"state": "running", "step": msg, "steps": steps[-12:],
                         "filename": filename, "applied": apply,
                         "seconds": round(time.time() - started)})

    local = f"/tmp/{job}.csv"
    try:
        s3.download_file(BUCKET, f"uploads/{job}.csv", local)
        progress("uploaded file received")
        report = run_pipeline(local, apply=apply, batch_label=filename,
                              progress=progress)
        put_status(job, {"state": "done", "filename": filename,
                         "seconds": round(time.time() - started),
                         "report": report})
    except Exception as e:
        # A failed job must still be readable by the UI — a silent job that
        # never finishes is indistinguishable from a slow one.
        put_status(job, {"state": "error", "filename": filename,
                         "seconds": round(time.time() - started),
                         "error": str(e)[:500],
                         "trace": traceback.format_exc()[-2000:]})
    finally:
        if os.path.exists(local):
            os.remove(local)


def run_dispatch_job(job: str, kind: str, routing: dict, apply: bool) -> None:
    """The two dispatch jobs a Hive agent calls. Same S3 status pattern as the
    ingest job, so /status serves all three."""
    started = time.time()
    steps: list[str] = []

    def progress(msg: str) -> None:
        steps.append(msg)
        put_status(job, {"state": "running", "kind": kind, "step": msg,
                         "steps": steps[-12:], "applied": apply,
                         "seconds": round(time.time() - started)})

    try:
        # This job always goes through the provider factory — nothing
        # monkeypatches this module, so there's no test relying on a
        # specific vendor here. `deploy.sh` copies the whole tools/ingest
        # directory on every deploy, so provider.py and instantly.py ship
        # automatically — no separate step to remember there.
        #
        # `SENDING_PROVIDER` itself is a DIFFERENT story: `deploy.sh`'s
        # `aws lambda update-function-configuration --environment
        # "$ENVVARS"` REPLACES the Lambda's whole environment on every
        # deploy, and `$ENVVARS` does not list `SENDING_PROVIDER` — so a
        # value set by hand (console or `aws lambda update-function-
        # configuration`) survives only until the next `deploy.sh` run,
        # which silently wipes it back to unset (the factory's "instantly"
        # default) with no error anywhere. `deploy.sh` is not this
        # package's file to fix in this pass — flagged in
        # tools/ingest/CLAUDE.md and for Luka as an open issue: either add
        # `SENDING_PROVIDER=${SENDING_PROVIDER:-}` to `$ENVVARS` so a
        # redeploy preserves whatever the operator set, or read it from
        # `.env` the same way `ATTIO_API_KEY` already is.
        d = Dispatcher(Attio(dry_run=not apply), sending_provider.get(dry_run=not apply))
        if kind == "dispatch_prepare":
            result = d.prepare(progress)
        else:
            result = d.execute(routing, progress)
        put_status(job, {"state": "done", "kind": kind, "applied": apply,
                         "seconds": round(time.time() - started),
                         "result": result})
    except Exception as e:
        put_status(job, {"state": "error", "kind": kind,
                         "seconds": round(time.time() - started),
                         "error": str(e)[:500],
                         "trace": traceback.format_exc()[-2000:]})


# ───────────────────────────────────────────────────────────────── http mode

def http(event: dict) -> dict:
    ctx = event.get("requestContext", {}).get("http", {})
    method = ctx.get("method", "GET")
    path = ctx.get("path", "/").rstrip("/") or "/"

    if method == "OPTIONS":
        return {"statusCode": 204, "headers": CORS, "body": ""}

    query = event.get("queryStringParameters") or {}

    # Event ingress — instantly, heyreach and smartlead. Sits ahead of the
    # x-auth gate because none of the three carries this app's own auth
    # header; all three authenticate with the shared `?k=` secret in the
    # URL instead. Handled INLINE, not as a job: a webhook wants a fast 200
    # (or, for smartlead, a fast 401 on a bad signature) or it retries.
    #
    # Order below is the design (context/process/10-smartlead-migration.md
    # §2.7) and it is load-bearing:
    #   1. the `?k=` shared-secret gate FIRST — a cheap outer gate that
    #      keeps scanners out of the crypto path below, unchanged, still a
    #      401.
    #   2. the header map, needed before anything else on this path.
    #   3. the EXACT raw bytes (`events.raw_body`, base64-aware) — never
    #      `json.dumps(json.loads(body))` on this path, for any source:
    #      re-serialising changes the exact bytes a signature was computed
    #      over.
    #   4. `events.verify_webhook_request` — per-source. instantly and
    #      heyreach are UNVERIFIED SOURCES BY DESIGN (neither vendor signs
    #      its webhooks); it returns True for them unchanged and they reach
    #      step 5 exactly as before. smartlead is the one source that
    #      actually checks a signature, and now returns one of THREE
    #      things, never conflated (review fix, 2026-09-15, high): True
    #      (verified), False (a genuine bad signature — 401, NEVER 200:
    #      Smartlead treats 4xx as a permanent failure with no retry,
    #      which is the correct outcome for a bad signer), or None
    #      (SMARTLEAD_WEBHOOK_SECRET missing from this Lambda's own
    #      environment — a misconfiguration, not a bad signer, and a 500
    #      so Smartlead's retry can recover once the secret is restored,
    #      rather than the same permanent-failure 401 a bad signature
    #      gets). Never log the signature or the secret — only the
    #      source and whether a signature header was even present.
    #   5. only now does the body get parsed as JSON.
    #   6. handed to events.handle, inside the existing try/except — the
    #      except still returns 200 with the error in the body, because a
    #      500 makes the provider retry forever on a payload we will never
    #      parse. `seen_store=WEBHOOK_SEEN_STORE` rides along (review fix,
    #      2026-09-15): every invocation here builds a brand new `Ledger`,
    #      so that in-memory dedupe alone cannot catch a genuine retry —
    #      a SEPARATE invocation minutes later, per Smartlead's own retry
    #      schedule. `WEBHOOK_SEEN_STORE` (`S3SeenStore`, above) is the
    #      state that actually outlives one invocation.
    # `run_dispatch_job` needs no further change: it already goes through
    # `sending_provider.get()`.
    if path.startswith("/webhook/") and method == "POST":
        source = path.rsplit("/", 1)[-1]
        if not WEBHOOK_SECRET or query.get("k") != WEBHOOK_SECRET:
            return reply(401, {"error": "unauthorized"})
        headers = {str(k).lower(): v for k, v in (event.get("headers") or {}).items()}
        raw = events_mod.raw_body(event)
        verified = events_mod.verify_webhook_request(source, headers, raw)
        if verified is None:
            # Review fix (2026-09-15, high): SMARTLEAD_WEBHOOK_SECRET is
            # absent from THIS invocation's environment — most likely
            # deploy.sh's documented hazard (tools/ingest/CLAUDE.md §3):
            # `aws lambda update-function-configuration --environment`
            # replaces the whole environment on every deploy, and
            # $ENVVARS never lists this var, so a value set by hand
            # survives only until the next unrelated deploy. This is a
            # MISCONFIGURATION, never a bad signature, and must never
            # answer the same 401 a bad signer gets: Smartlead treats 4xx
            # as a permanent failure with no retry, so a 401 here would
            # silently and permanently drop every webhook from the
            # moment the secret went missing, indistinguishable in the
            # logs from a genuine bad signer. 500 instead — a 5xx IS
            # retried, so restoring the secret still recovers whatever
            # arrives inside Smartlead's own retry window.
            print(f"webhook {source}: SMARTLEAD_WEBHOOK_SECRET is not set in "
                  "this Lambda's environment - failing 500 (retried), never 401")
            return reply(500, {"error": "webhook secret not configured"})
        if not verified:
            print(f"webhook {source}: bad signature "
                  f"(signature header present: {'x-smartlead-signature' in headers})")
            return reply(401, {"error": "bad signature"})
        try:
            payload = json.loads(raw or b"{}")
        except ValueError:
            return reply(400, {"error": "body must be JSON"})
        try:
            result = handle_event(source, payload, Attio(dry_run=False),
                                  event_id=headers.get("x-request-id"), headers=headers,
                                  seen_store=WEBHOOK_SEEN_STORE)
        except Exception as e:
            # Always 200. A 500 makes the provider retry forever on a payload
            # we will never parse; the error belongs in our logs, not in a
            # retry storm.
            print(f"webhook {source} failed: {e}\n{traceback.format_exc()[-1500:]}")
            return reply(200, {"ok": False, "error": str(e)[:300]})
        return reply(200, result)

    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    if headers.get("x-auth") != PASSWORD:
        return reply(401, {"error": "unauthorized"})

    body = {}
    if event.get("body"):
        try:
            body = json.loads(event["body"])
        except ValueError:
            return reply(400, {"error": "body must be JSON"})

    # 1 — hand the browser a presigned PUT so the CSV never passes through here.
    if path == "/presign" and method == "POST":
        job = uuid.uuid4().hex[:12]
        url = s3.generate_presigned_url(
            "put_object",
            Params={"Bucket": BUCKET, "Key": f"uploads/{job}.csv",
                    "ContentType": "text/csv"},
            ExpiresIn=900)
        return reply(200, {"job": job, "url": url})

    # 2 — kick off the run. Async, because it outlives any HTTP request.
    if path == "/run" and method == "POST":
        job = body.get("job")
        if not job or not job.isalnum():
            return reply(400, {"error": "job id required"})
        apply = bool(body.get("apply"))
        filename = str(body.get("filename") or "upload.csv")[:200]
        put_status(job, {"state": "queued", "filename": filename, "applied": apply})
        lam.invoke(FunctionName=FUNCTION, InvocationType="Event",
                   Payload=json.dumps({"job": job, "apply": apply,
                                       "filename": filename}).encode())
        return reply(202, {"job": job, "state": "queued", "applied": apply})

    # Dispatch — the two operations a Hive agent runs. Both are jobs for the
    # same reason ingest is: a queue sweep over 37k people outlives any HTTP
    # request. The agent starts one, then polls /status.
    if path == "/dispatch/prepare" and method == "POST":
        job = uuid.uuid4().hex[:12]
        put_status(job, {"state": "queued", "kind": "dispatch_prepare"})
        lam.invoke(FunctionName=FUNCTION, InvocationType="Event",
                   Payload=json.dumps({"job": job, "kind": "dispatch_prepare"}).encode())
        return reply(202, {"job": job, "state": "queued"})

    if path == "/dispatch/execute" and method == "POST":
        routing = body.get("routing")
        if not isinstance(routing, dict) or not routing:
            return reply(400, {"error": "routing required: {segment key: [instantly campaign ids]}"})
        if not all(isinstance(v, list) and all(isinstance(c, str) for c in v)
                   for v in routing.values()):
            return reply(400, {"error": "every routing value must be a list of campaign id strings"})
        apply = bool(body.get("apply"))
        job = uuid.uuid4().hex[:12]
        put_status(job, {"state": "queued", "kind": "dispatch_execute", "applied": apply})
        lam.invoke(FunctionName=FUNCTION, InvocationType="Event",
                   Payload=json.dumps({"job": job, "kind": "dispatch_execute",
                                       "routing": routing, "apply": apply}).encode())
        return reply(202, {"job": job, "state": "queued", "applied": apply})

    # 3 — poll.
    if path.startswith("/status") and method == "GET":
        job = (event.get("queryStringParameters") or {}).get("job") \
            or urllib.parse.unquote(path.rsplit("/", 1)[-1])
        if not job or not job.isalnum():
            return reply(400, {"error": "job id required"})
        status = get_status(job)
        if status is None:
            return reply(404, {"error": "unknown job"})
        return reply(200, status)

    return reply(404, {"error": f"no route for {method} {path}"})


def handler(event: dict, context) -> dict | None:
    # Async self-invocation carries a bare {"job": ...}; the Function URL always
    # carries requestContext. That's the discriminator.
    if "job" in event and "requestContext" not in event:
        kind = event.get("kind", "ingest")
        if kind in ("dispatch_prepare", "dispatch_execute"):
            run_dispatch_job(event["job"], kind,
                             event.get("routing") or {}, bool(event.get("apply")))
        else:
            run_job(event["job"], bool(event.get("apply")),
                    event.get("filename", "upload.csv"))
        return None
    return http(event)
