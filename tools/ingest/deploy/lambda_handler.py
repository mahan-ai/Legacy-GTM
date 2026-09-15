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

from ingest.attio import Attio
from ingest.dispatch import Dispatcher
from ingest import provider as sending_provider
from ingest.events import handle as handle_event
from ingest.pipeline import run_pipeline

BUCKET = os.environ["INGEST_BUCKET"]
PASSWORD = os.environ["APP_PASSWORD"]
# Separate from APP_PASSWORD on purpose: a webhook URL is pasted into
# third-party dashboards and appears in their logs. Leaking it must not
# expose the dispatch API.
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "")
FUNCTION = os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "")

s3 = boto3.client("s3")
lam = boto3.client("lambda")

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

    # Event ingress. Sits ahead of the x-auth gate because neither provider can
    # send a custom header — they carry the secret in the URL instead. Handled
    # INLINE, not as a job: a webhook wants a fast 200 or it retries.
    if path.startswith("/webhook/") and method == "POST":
        source = path.rsplit("/", 1)[-1]
        if not WEBHOOK_SECRET or query.get("k") != WEBHOOK_SECRET:
            return reply(401, {"error": "unauthorized"})
        try:
            payload = json.loads(event.get("body") or "{}")
        except ValueError:
            return reply(400, {"error": "body must be JSON"})
        try:
            result = handle_event(source, payload, Attio(dry_run=False))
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
