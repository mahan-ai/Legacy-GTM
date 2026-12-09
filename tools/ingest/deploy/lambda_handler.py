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
import urllib.request
import uuid

import boto3
from botocore.exceptions import ClientError

from ingest.attio import Attio
from ingest.dispatch import Dispatcher
from ingest import provider as sending_provider
from ingest.events import handle as handle_event
from ingest import events as events_mod
from ingest import jev
from ingest import dev_fixtures
from ingest.pipeline import run_pipeline
from ingest.phone_find import find_and_write as find_phone
from ingest.linkedin_find import find_and_write as find_linkedin

# Code failures -> Better Stack (2026-10-19). observe.py sits at the zip root;
# a local import of this file finds it under tools/.
try:
    import observe
except ImportError:
    from tools import observe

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
# --environment "$ENVVARS"` REPLACES the whole environment on every deploy.
# Decision (2026-09-15 23:51, context/process/decisions.md): `deploy.sh`'s
# `$ENVVARS` now lists all three of `SMARTLEAD_API_KEY`,
# `SMARTLEAD_WEBHOOK_SECRET` and `SLACK_WEBHOOK_URL`, so a value set by hand
# on the Lambda now survives a redeploy instead of being silently wiped —
# the wipe hazard this comment used to describe is resolved for these three
# vars specifically (other vars not yet in `$ENVVARS` can still be wiped).
# Review fix (2026-09-15, high), now superseded by the decision above: a
# missing `SMARTLEAD_WEBHOOK_SECRET` used to answer a Smartlead webhook 500
# (retried), distinct from the 401 a bad signature gets (permanent, never
# retried). That distinction is gone because the 500 path itself is gone —
# `events.verify_webhook_request` now treats "no secret configured" as a
# supported auth mode (token-only, or unverified-signature), never a
# misconfiguration — see that function's docstring and `http()`'s webhook
# route, below.

s3 = boto3.client("s3")
lam = boto3.client("lambda")

# Slack notifier. Positive-reply alerts go to #alerts in the Nairon AI
# workspace through the nairon_ai_agent bot (Luka, 2026-10-07), the same
# bot and channel the daily planner summary uses (SLACK_BOT_TOKEN +
# SLACK_ALERTS_CHANNEL). The incoming-webhook path stays as a fallback. Sent
# means Slack itself said so: `ok: true` from chat.postMessage, or the body
# "ok" from a webhook. A 200 alone proved nothing: the .env webhook was a
# placeholder that answered 200 with a docs page, and every alert since
# 2026-09-15 was reported sent while reaching no workspace at all.
# `events.SLACK_NOTIFIER` stays None (its own default) when neither is set,
# and `events.notify_slack` routes the message to the durable Attio task.
SLACK_BOT_TOKEN = os.environ.get("SLACK_BOT_TOKEN", "")
SLACK_ALERTS_CHANNEL = os.environ.get("SLACK_ALERTS_CHANNEL", "")
SLACK_WEBHOOK_URL = os.environ.get("SLACK_WEBHOOK_URL", "")


def _slack_post(text: str, blocks: list | None = None) -> bool:
    """chat.postMessage to #alerts as the bot: the Block Kit `blocks` when
    given, `text` as the notification fallback. Never raises, never logs the
    token."""
    # No link or media previews under a card (Luka 2026-11-16: "is there
    # anyway that we can avoid these previews completely?").
    message = {"channel": SLACK_ALERTS_CHANNEL, "text": text, "unfurl_links": False, "unfurl_media": False}
    if blocks:
        message["blocks"] = blocks
    try:
        req = urllib.request.Request(
            "https://slack.com/api/chat.postMessage",
            data=json.dumps(message).encode(),
            headers={"Content-Type": "application/json; charset=utf-8",
                     "Authorization": f"Bearer {SLACK_BOT_TOKEN}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read() or b"{}").get("ok") is True
    except Exception:
        return False


def _slack_notify(text: str, blocks: list | None = None) -> bool:
    """POSTs `{"text": text}` to the incoming-webhook URL. Slack answers a
    delivered webhook with the literal body `ok`. Never raises, never logs
    the URL (it's a bearer credential in this scheme)."""
    try:
        req = urllib.request.Request(
            SLACK_WEBHOOK_URL,
            data=json.dumps({"text": text, "unfurl_links": False, "unfurl_media": False,
                             **({"blocks": blocks} if blocks else {})}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.read().strip() == b"ok"
    except Exception:
        return False


# Riverwell cards read the contact's title and level from the Riverwell sheets
# (events.riverwell_contact, 2026-11-16) as crm@naironai.com, the same OAuth
# client and refresh token the reply agent uses for the reply sheet. Missing
# credentials leave events.SHEET_READER None: the card posts without them.
GSHEETS_CLIENT_ID = os.environ.get("GSHEETS_CLIENT_ID", "")
GSHEETS_CLIENT_SECRET = os.environ.get("GSHEETS_CLIENT_SECRET", "")
GSHEETS_REFRESH_TOKEN = os.environ.get("GSHEETS_REFRESH_TOKEN", "")
_GOOGLE_TOKEN = {"value": "", "expires": 0.0}


def _google_token() -> str:
    if _GOOGLE_TOKEN["value"] and time.time() < _GOOGLE_TOKEN["expires"]:
        return _GOOGLE_TOKEN["value"]
    form = urllib.parse.urlencode({"client_id": GSHEETS_CLIENT_ID, "client_secret": GSHEETS_CLIENT_SECRET,
                                   "refresh_token": GSHEETS_REFRESH_TOKEN,
                                   "grant_type": "refresh_token"}).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=form, method="POST")
    with urllib.request.urlopen(req, timeout=8) as resp:
        body = json.loads(resp.read())
    _GOOGLE_TOKEN.update(value=body["access_token"], expires=time.time() + int(body.get("expires_in", 3600)) - 120)
    return _GOOGLE_TOKEN["value"]


def _sheet_values(sheet_id: str, a1_range: str) -> list:
    """One Sheets values read. Raises on any failure; the caller
    (events.riverwell_contact) turns that into no extra card fields."""
    url = (f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}/values/"
           f"{urllib.parse.quote(a1_range)}")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {_google_token()}"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        return json.loads(resp.read()).get("values", [])


if GSHEETS_CLIENT_ID and GSHEETS_CLIENT_SECRET and GSHEETS_REFRESH_TOKEN:
    events_mod.SHEET_READER = _sheet_values

if SLACK_BOT_TOKEN and SLACK_ALERTS_CHANNEL:
    events_mod.SLACK_NOTIFIER = _slack_post
elif SLACK_WEBHOOK_URL:
    events_mod.SLACK_NOTIFIER = _slack_notify

# Riverwell's own Slack (Mahan, 2026-11-26): Riverwell reply cards also post
# to #alerts-sellers / #alerts-buyers in the Riverwell workspace as the
# Riverwell Alerts Slack app (events.RIVERWELL_NOTIFIERS). An app, never an
# incoming-webhook URL (Luka, 2026-11-26: "Don't integrate with slack URLs,
# integrate with a slack app"; same rule as the Nairon app, WPU16). The bot
# token is a secret: only ever in the Authorization header, never logged. A
# side whose channel id is unset (dev, or before it is in .env) = off, and the
# #alerts card above is unchanged either way.
RIVERWELL_SLACK_BOT_TOKEN = os.environ.get("RIVERWELL_SLACK_BOT_TOKEN", "")
RIVERWELL_SLACK_CHANNELS = {"sellers": os.environ.get("RIVERWELL_SLACK_SELLERS_CHANNEL", ""),
                            "buyers": os.environ.get("RIVERWELL_SLACK_BUYERS_CHANNEL", "")}


def _riverwell_post(channel: str, base: str = "https://slack.com/api/"):
    """A `(text, blocks) -> bool` that posts the card to one channel with
    chat.postMessage as the Riverwell app. Sent = Slack's own `ok: true`.
    Never raises."""
    def post(text: str, blocks: list | None = None) -> bool:
        message = {"channel": channel, "text": text, "unfurl_links": False, "unfurl_media": False}
        if blocks:
            message["blocks"] = blocks
        try:
            req = urllib.request.Request(
                base + "chat.postMessage",
                data=json.dumps(message).encode(),
                headers={"Content-Type": "application/json; charset=utf-8",
                         "Authorization": f"Bearer {RIVERWELL_SLACK_BOT_TOKEN}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                return json.loads(resp.read() or b"{}").get("ok") is True
        except Exception:
            return False
    return post


if RIVERWELL_SLACK_BOT_TOKEN.startswith("xoxb-"):
    for _side, _channel in RIVERWELL_SLACK_CHANNELS.items():
        if _channel:
            events_mod.RIVERWELL_NOTIFIERS[_side] = _riverwell_post(_channel)

# Reply triage (Luka, 2026-10-07): install Jev as the reply classifier only
# when TYPESAFE_API_KEY is configured, exactly like the Slack notifier
# above. Unset leaves `events.REPLY_CLASSIFIER` at its own None default, and
# every reply then reads human (fail open) — never a crash, never a quiet
# reply. `jev.classify_reply` never raises and never logs the key or the
# reply text; it adds one 70-500 ms call per reply, 5 s at worst.
TYPESAFE_API_KEY = os.environ.get("TYPESAFE_API_KEY", "")


def _jev_classify(text: str) -> dict | None:
    return jev.classify_reply(text, api_key=TYPESAFE_API_KEY)


if TYPESAFE_API_KEY:
    events_mod.REPLY_CLASSIFIER = _jev_classify

# Fast reply (2026-10-08): with REPLY_AGENT_FUNCTION set, every reply from a
# known person is handed to the reply-agent Lambda (`deploy/reply_handler.py`)
# as an async invoke, and that agent owns the lead's Slack thread. Unset
# (prod today) leaves `events.REPLY_HANDOFF` at None and nothing changes.
# The payload is ids, verdicts and the reply itself; never logged here.
REPLY_AGENT_FUNCTION = os.environ.get("REPLY_AGENT_FUNCTION", "")


def _reply_handoff(event: dict) -> bool:
    try:
        resp = lam.invoke(FunctionName=REPLY_AGENT_FUNCTION, InvocationType="Event",
                          Payload=json.dumps({"kind": "reply", "event": event},
                                             default=str).encode())
        return resp.get("StatusCode") == 202
    except Exception as e:
        print(f"reply handoff to {REPLY_AGENT_FUNCTION} failed: {type(e).__name__}")
        return False


if REPLY_AGENT_FUNCTION:
    events_mod.REPLY_HANDOFF = _reply_handoff
# A reply from a person Attio does not know, in a referral campaign, is still
# handed off (events.REFERRAL_CAMPAIGN_IDS): ids from the same JSON the agent reads.
try:
    events_mod.REFERRAL_CAMPAIGN_IDS = frozenset(
        str(v) for v in (json.loads(os.environ.get("REFERRAL_CAMPAIGNS_JSON") or "{}") or {}).values() if v)
except ValueError:
    events_mod.REFERRAL_CAMPAIGN_IDS = frozenset()

# Dev fixture overlay (2026-10-08): DEV_FIXTURES=1 is set only on the -dev
# Lambdas (deploy/deploy-dev.sh). The webhook route then resolves people
# from fixtures/dev_reply_leads.json and records every Attio write instead
# of making it; no Attio client is ever built on that path.
DEV_FIXTURES = dev_fixtures.enabled()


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

    def __init__(self, bucket: str, client=None, prefix: str = "webhook-seen/") -> None:
        self.bucket = bucket
        self.client = client or s3
        self.prefix = prefix

    def _key(self, key: str) -> str:
        return f"{self.prefix}{urllib.parse.quote(key, safe='')}"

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
# WEBHOOK_SEEN_PREFIX (2026-10-08): the dev Lambda's role can only touch
# `dev/*`, so dev sets `dev/webhook-seen/`. Unset keeps prod's key names.
WEBHOOK_SEEN_STORE = S3SeenStore(BUCKET, prefix=os.environ.get("WEBHOOK_SEEN_PREFIX")
                                 or "webhook-seen/")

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
        observe.report(e, tool="gtm-ingest.job", job=job, filename=filename)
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
        observe.report(e, tool="gtm-ingest.dispatch", job=job, kind=kind, applied=apply)


def run_phone_find_job(job: str, record_id: str, email: str | None,
                       linkedin_url: str | None, full_name: str | None) -> None:
    """The mobile-number button's job (Luka, 2026-10-21): async because the
    four-step waterfall's worst case (two Apify runs plus two treg calls,
    each with its own retry backoff) can run past a synchronous HTTP
    block's timeout. Writes straight to the person's Attio record
    (`phone_find.find_and_write`); the Attio workflow that fired this never
    gets a result back, only the 202 — the record itself is the answer."""
    started = time.time()
    try:
        result = find_phone(record_id=record_id, email=email,
                            linkedin_url=linkedin_url, full_name=full_name,
                            attio=Attio(dry_run=False))
        put_status(job, {"state": "done", "kind": "phone_find",
                         "seconds": round(time.time() - started),
                         "result": {"found": result.found, "phone": result.phone,
                                    "provider": result.provider,
                                    "cost_usd": result.cost_usd,
                                    "steps": result.steps, "write": result.write,
                                    "error": result.error}})
    except Exception as e:
        put_status(job, {"state": "error", "kind": "phone_find",
                         "seconds": round(time.time() - started),
                         "error": str(e)[:500],
                         "trace": traceback.format_exc()[-2000:]})
        observe.report(e, tool="gtm-ingest.phone_find", job=job, record_id=record_id)


def run_linkedin_find_job(job: str, record_id: str, email: str | None) -> None:
    """The LinkedIn-URL button's job (Luka, 2026-10-22): same async-job
    shape as `run_phone_find_job` and for the same reason — a treg call
    can run past a synchronous HTTP block's timeout. Writes straight to
    the person's Attio record (`linkedin_find.find_and_write`)."""
    started = time.time()
    try:
        result = find_linkedin(record_id=record_id, email=email, attio=Attio(dry_run=False))
        put_status(job, {"state": "done", "kind": "linkedin_find",
                         "seconds": round(time.time() - started),
                         "result": {"found": result.found, "linkedin_url": result.linkedin_url,
                                    "provider": result.provider, "cost_usd": result.cost_usd,
                                    "steps": result.steps, "write": result.write,
                                    "error": result.error}})
    except Exception as e:
        put_status(job, {"state": "error", "kind": "linkedin_find",
                         "seconds": round(time.time() - started),
                         "error": str(e)[:500],
                         "trace": traceback.format_exc()[-2000:]})
        observe.report(e, tool="gtm-ingest.linkedin_find", job=job, record_id=record_id)


# ───────────────────────────────────────────────────────────────── http mode

def http(event: dict) -> dict:
    ctx = event.get("requestContext", {}).get("http", {})
    method = ctx.get("method", "GET")
    path = ctx.get("path", "/").rstrip("/") or "/"

    if method == "OPTIONS":
        return {"statusCode": 204, "headers": CORS, "body": ""}

    query = event.get("queryStringParameters") or {}

    # Event ingress — instantly and smartlead, on the generic
    # POST /webhook/<source> route. Sits ahead of the x-auth gate because
    # neither carries this app's own auth header; both authenticate with
    # the shared `?k=` secret in the URL instead. Handled INLINE, not as a
    # job: a webhook wants a fast 200 (or, for smartlead, a fast 401 on a
    # bad signature) or it retries. Any other source except `unipile`
    # (refused outright, see `events.verify_webhook_request`) — HeyReach
    # included, retired 2026-09-24 (decisions.md 2026-09-24 17:26) — passes
    # the signature gate and answers 200 with `events:unknown_source` from
    # `events.handle`. LinkedIn activity reaches Attio only through the
    # LinkedIn engine's own mirror (tools/linkedin/convex/attio.ts), never
    # through here.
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
    #   4. `events.verify_webhook_request` — per-source. instantly is an
    #      UNVERIFIED SOURCE BY DESIGN (the vendor signs nothing); it
    #      returns True for it unchanged and it reaches step 5 exactly as
    #      before. smartlead is the one source that
    #      actually checks a signature. Decision (2026-09-15 23:51,
    #      context/process/decisions.md): this now returns a plain bool,
    #      never None — a missing SMARTLEAD_WEBHOOK_SECRET is a SUPPORTED
    #      auth mode (Smartlead's signing-secret source is undocumented),
    #      not a misconfiguration to 500 on. False is still ALWAYS a 401
    #      (Smartlead treats 4xx as a permanent failure with no retry, the
    #      correct outcome for a request that failed to prove who sent
    #      it) — a secret genuinely configured that Smartlead fails to
    #      match, or that carries no signature header at all. True passes
    #      through under one of four modes; `events.webhook_auth_flag`
    #      names WHICH one (`events:token_only_auth` /
    #      `events:signature_unverified` / `None` when a configured secret
    #      verified normally) so every run report shows it. Never log the
    #      signature or the secret — only the source and whether a
    #      signature header was even present.
    #   5. only now does the body get parsed as JSON.
    #   6. handed to events.handle, inside the existing try/except — the
    #      except still returns 200 with the error in the body, because a
    #      500 makes the provider retry forever on a payload we will never
    #      parse. `seen_store=WEBHOOK_SEEN_STORE` rides along (review fix,
    #      2026-09-15): every invocation here builds a brand new `Ledger`,
    #      so that in-memory dedupe alone cannot catch a genuine retry —
    #      a SEPARATE invocation minutes later, per Smartlead's own retry
    #      schedule. `WEBHOOK_SEEN_STORE` (`S3SeenStore`, above) is the
    #      state that actually outlives one invocation. `auth_flag=auth_flag`
    #      rides along too, so `events.handle` can put it on the ledger.
    # `run_dispatch_job` needs no further change: it already goes through
    # `sending_provider.get()`.
    if path.startswith("/webhook/") and method == "POST":
        source = path.rsplit("/", 1)[-1]
        if not WEBHOOK_SECRET or query.get("k") != WEBHOOK_SECRET:
            return reply(401, {"error": "unauthorized"})
        headers = {str(k).lower(): v for k, v in (event.get("headers") or {}).items()}
        raw = events_mod.raw_body(event)
        verified = events_mod.verify_webhook_request(source, headers, raw)
        if not verified:
            print(f"webhook {source}: bad signature "
                  f"(signature header present: {'x-smartlead-signature' in headers})")
            return reply(401, {"error": "bad signature"})
        # Decision (2026-09-15 23:51, context/process/decisions.md): a
        # missing SMARTLEAD_WEBHOOK_SECRET is no longer a misconfiguration —
        # it's a supported auth mode (the `?k=` URL token alone, checked
        # above this whole block, is still the first gate for every
        # source). The old `if verified is None: return 500` branch is
        # gone; `verify_webhook_request` never returns None any more.
        # `webhook_auth_flag` records WHICH mode this delivery came in
        # under, so every report shows it, without changing whether the
        # request is let through.
        auth_flag = events_mod.webhook_auth_flag(source, headers)
        if auth_flag == "events:signature_unverified":
            # This is how we'll learn Smartlead signs, once it does: never
            # print the signature value itself, only that one arrived.
            print(f"webhook {source}: signature header present but no "
                  "SMARTLEAD_WEBHOOK_SECRET configured - accepted on the "
                  "URL token alone, signature not verified")
        try:
            payload = json.loads(raw or b"{}")
        except ValueError:
            return reply(400, {"error": "body must be JSON"})
        try:
            crm = dev_fixtures.DevFixtureAttio() if DEV_FIXTURES else Attio(dry_run=False)
            result = handle_event(source, payload, crm,
                                  event_id=headers.get("x-request-id"), headers=headers,
                                  seen_store=WEBHOOK_SEEN_STORE, auth_flag=auth_flag)
        except Exception as e:
            # Always 200. A 500 makes the provider retry forever on a payload
            # we will never parse; the error belongs in our logs, not in a
            # retry storm.
            print(f"webhook {source} failed: {e}\n{traceback.format_exc()[-1500:]}")
            # failure-alerts (2026-10-09): a reply that failed here is never
            # silent: one short #alerts line (lead, campaign, short reason;
            # never the reply or a key). Other events stay log-only.
            alerted = events_mod.alert_ingest_failure(source, payload, e)
            observe.report(e, tool="gtm-ingest.webhook", source=source)
            return reply(200, {"ok": False, "error": str(e)[:300], "failure_alerted": alerted})
        if DEV_FIXTURES:
            result["dev_fixture_writes"] = crm.writes
        if DEV_FIXTURES or "reply_handoff" in result:
            # Ids and verdicts only, never the reply text.
            print("webhook result " + json.dumps({
                "source": source, "id": result.get("id"), "event": result.get("event"),
                "person": result.get("person"), "enrollment": result.get("enrollment"),
                "unknown_person": bool(result.get("unknown_person")),
                "duplicate": bool(result.get("duplicate")),
                "reply_handoff": result.get("reply_handoff"),
                "dev_fixtures": DEV_FIXTURES,
                "dev_fixture_writes": len(result.get("dev_fixture_writes") or []),
            }, default=str))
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

    # The mobile-number button (Luka, 2026-10-21): an Attio Record action
    # workflow's HTTP Request block calls this with the person it's
    # running on. Async, same reasoning as /run — see run_phone_find_job.
    if path == "/phone/find" and method == "POST":
        record_id = str(body.get("record_id") or "")
        email = (body.get("email") or "").strip() or None
        linkedin_url = (body.get("linkedin_url") or "").strip() or None
        full_name = (body.get("full_name") or "").strip() or None
        if not record_id or not (email or linkedin_url):
            return reply(400, {"error": "record_id and (email or linkedin_url) required"})
        job = uuid.uuid4().hex[:12]
        put_status(job, {"state": "queued", "kind": "phone_find", "record_id": record_id})
        lam.invoke(FunctionName=FUNCTION, InvocationType="Event",
                   Payload=json.dumps({"job": job, "kind": "phone_find",
                                       "record_id": record_id, "email": email,
                                       "linkedin_url": linkedin_url,
                                       "full_name": full_name}).encode())
        return reply(202, {"job": job, "state": "queued"})

    # The LinkedIn-URL button (Luka, 2026-10-22): backfills `linkedin` so
    # the phone waterfall's `parvenu` step has something to work with.
    # Same shape as /phone/find.
    if path == "/linkedin/find" and method == "POST":
        record_id = str(body.get("record_id") or "")
        email = (body.get("email") or "").strip() or None
        if not record_id or not email:
            return reply(400, {"error": "record_id and email required"})
        job = uuid.uuid4().hex[:12]
        put_status(job, {"state": "queued", "kind": "linkedin_find", "record_id": record_id})
        lam.invoke(FunctionName=FUNCTION, InvocationType="Event",
                   Payload=json.dumps({"job": job, "kind": "linkedin_find",
                                       "record_id": record_id, "email": email}).encode())
        return reply(202, {"job": job, "state": "queued"})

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


class _S3Doc:
    """One small JSON document in the bucket (the inbox check's state)."""

    def __init__(self, key: str) -> None:
        self.key = key

    def get(self) -> dict | None:
        try:
            obj = s3.get_object(Bucket=BUCKET, Key=self.key)
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                return None
            raise
        return json.loads(obj["Body"].read() or b"null")

    def put(self, doc: dict) -> None:
        s3.put_object(Bucket=BUCKET, Key=self.key, Body=json.dumps(doc, default=str).encode(),
                      ContentType="application/json")


def run_inbox_check(apply: bool) -> dict:
    """Our 2-minute reply check for Microsoft senders (inbox_check.py):
    EventBridge every 2 minutes in prod, `inbox_check --env dev` by hand.
    Each reply it finds goes through the same `handle_event` path a
    Smartlead webhook takes (same seen store: never twice)."""
    from ingest import inbox_check
    crm = dev_fixtures.DevFixtureAttio() if DEV_FIXTURES else Attio(dry_run=False)
    prefix = os.environ.get("INBOX_CHECK_PREFIX") or "inbox-check/"

    def handle(payload: dict, event_id: str) -> dict:
        return handle_event("smartlead", payload, crm, event_id=event_id,
                            seen_store=WEBHOOK_SEEN_STORE)

    return inbox_check.run_from_env(apply=apply, store=_S3Doc(f"{prefix}state.json"), handle=handle)


def handler(event: dict, context) -> dict | None:
    if event.get("kind") == "riverwell_daily" and "requestContext" not in event:
        # The Riverwell daily GTM report (riverwell_daily.py, Mahan 2026-12-05):
        # EventBridge 00:30 UTC daily, {"kind": "riverwell_daily", "apply": true},
        # one checklist in #daily-gtm-report. Read-only apart from that post.
        from ingest import riverwell_daily
        try:
            result = riverwell_daily.run_from_env(apply=bool(event.get("apply")), day=event.get("date"))
            return {k: v for k, v in result.items() if k != "text"}
        except Exception as e:
            observe.report(e, tool="gtm-ingest.riverwell_daily")
            raise
    if event.get("kind") == "riverwell_send_check" and "requestContext" not in event:
        # The Riverwell seller send check (riverwell_send_check.py, Mahan
        # 2026-12-06, the 40/40/20 rule): EventBridge 12:30 and 13:30 UTC daily,
        # {"kind": "riverwell_send_check", "apply": true}. Sets both seller
        # campaigns' daily caps and pauses/resumes second contacts.
        from ingest import riverwell_send_check
        try:
            return riverwell_send_check.run_from_env(apply=bool(event.get("apply")), day=event.get("date"))
        except Exception as e:
            observe.report(e, tool="gtm-ingest.riverwell_send_check")
            raise
    if event.get("kind") == "inbox_check" and "requestContext" not in event:
        try:
            return run_inbox_check(bool(event.get("apply", True)))
        except Exception as e:
            observe.report(e, tool="gtm-ingest.inbox_check")
            raise
    # Async self-invocation carries a bare {"job": ...}; the Function URL always
    # carries requestContext. That's the discriminator.
    if "job" in event and "requestContext" not in event:
        kind = event.get("kind", "ingest")
        if kind in ("dispatch_prepare", "dispatch_execute"):
            run_dispatch_job(event["job"], kind,
                             event.get("routing") or {}, bool(event.get("apply")))
        elif kind == "phone_find":
            run_phone_find_job(event["job"], event["record_id"], event.get("email"),
                               event.get("linkedin_url"), event.get("full_name"))
        elif kind == "linkedin_find":
            run_linkedin_find_job(event["job"], event["record_id"], event.get("email"))
        else:
            run_job(event["job"], bool(event.get("apply")),
                    event.get("filename", "upload.csv"))
        return None
    return http(event)
