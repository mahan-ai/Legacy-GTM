#!/usr/bin/env bash
#
# Deploy the ingest Lambda. Idempotent — safe to re-run; it creates what's
# missing and updates what exists.
#
#   ./tools/ingest/deploy/deploy.sh
#
# Reads from .env and sets as Lambda environment variables: INGEST_BUCKET,
# APP_PASSWORD, ATTIO_API_KEY, OPENROUTER_API_KEY, OPENROUTER_MODEL,
# INSTANTLY_API_KEY, WEBHOOK_SECRET, SMARTLEAD_API_KEY,
# SMARTLEAD_WEBHOOK_SECRET, SLACK_WEBHOOK_URL, SLACK_BOT_TOKEN and
# SLACK_ALERTS_CHANNEL (positive-reply alerts to #alerts, 2026-10-07),
# TYPESAFE_API_KEY (Jev reply
# triage, 2026-10-07; unset leaves the classifier uninstalled and every reply
# reads human), and SENDING_PROVIDER (defaults
# to `instantly` when unset, so a deploy run before the cutover carries no
# behaviour change and a deploy run after it carries the flip). Nothing
# secret is written to the repo — the environment is built into a gitignored
# temp file, passed to AWS as `file://`, and removed on exit.
#
# The pipeline has no third-party Python dependencies (stdlib only), so this is a
# plain zip rather than a container image — no ECR, no Docker, ~40KB upload.
set -euo pipefail

REGION="${AWS_REGION:-us-east-1}"
FUNCTION="gtm-ingest"
BUCKET="${INGEST_BUCKET:-gtm-hub-ingest-$(aws sts get-caller-identity --query Account --output text)}"
ROLE="gtm-ingest-role"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"

cd "$ROOT"
set -a; . ./.env; set +a
: "${ATTIO_API_KEY:?missing in .env}"
: "${APP_PASSWORD:?missing in .env}"

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
echo "account $ACCOUNT · region $REGION · bucket $BUCKET"

# ── S3 ───────────────────────────────────────────────────────────────────────
if ! aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  echo "creating bucket"
  if [ "$REGION" = "us-east-1" ]; then
    aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" >/dev/null
  else
    aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" \
      --create-bucket-configuration LocationConstraint="$REGION" >/dev/null
  fi
  # Uploads are lead data; nothing here should ever be public.
  aws s3api put-public-access-block --bucket "$BUCKET" \
    --public-access-block-configuration \
    "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true" >/dev/null
  # Uploaded CSVs are disposable once the report exists.
  aws s3api put-bucket-lifecycle-configuration --bucket "$BUCKET" \
    --lifecycle-configuration '{"Rules":[{"ID":"expire-uploads","Status":"Enabled",
      "Filter":{"Prefix":"uploads/"},"Expiration":{"Days":7}}]}' >/dev/null
fi

# The browser PUTs straight to S3, so the bucket needs to accept that origin.
aws s3api put-bucket-cors --bucket "$BUCKET" --cors-configuration \
  '{"CORSRules":[{"AllowedHeaders":["*"],"AllowedMethods":["PUT","GET"],
    "AllowedOrigins":["*"],"ExposeHeaders":["ETag"],"MaxAgeSeconds":3000}]}' >/dev/null

# ── IAM ──────────────────────────────────────────────────────────────────────
if ! aws iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
  echo "creating role"
  aws iam create-role --role-name "$ROLE" --assume-role-policy-document \
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow",
      "Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
  aws iam attach-role-policy --role-name "$ROLE" \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
  sleep 10  # IAM is eventually consistent; Lambda create fails without this
fi

# S3 for job state, and self-invoke so the API can hand off to the worker.
aws iam put-role-policy --role-name "$ROLE" --policy-name gtm-ingest-inline \
  --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[
    {\"Effect\":\"Allow\",\"Action\":[\"s3:GetObject\",\"s3:PutObject\"],
     \"Resource\":\"arn:aws:s3:::$BUCKET/*\"},
    {\"Effect\":\"Allow\",\"Action\":\"lambda:InvokeFunction\",
     \"Resource\":\"arn:aws:lambda:$REGION:$ACCOUNT:function:$FUNCTION\"}]}" >/dev/null

# ── package ──────────────────────────────────────────────────────────────────
BUILD=$(mktemp -d)
# The zip keeps the package named `ingest` at its root, so lambda_handler's
# imports don't depend on where the tool lives in the repo.
cp -R tools/ingest "$BUILD/ingest"
cp tools/ingest/deploy/lambda_handler.py "$BUILD/"
rm -rf "$BUILD/ingest/docs" "$BUILD/ingest/deploy"
find "$BUILD" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
find "$BUILD" -name 'bench_models.py' -delete 2>/dev/null || true
(cd "$BUILD" && zip -qr /tmp/gtm-ingest.zip .)
echo "package $(du -h /tmp/gtm-ingest.zip | cut -f1)"

# The `Variables={...}` shorthand parser breaks on any value containing `=`
# — this bit live 2026-09-16 when the Instantly key's base64 padding broke
# the deploy, and that deploy was finished by hand with
# `--environment file://env.json`. A JSON file has no such limit, so every
# value is written through a tiny stdlib json.dumps rather than hand-quoted
# into a string — never sed a secret into JSON.
ENVFILE=$(mktemp -t gtm-ingest-env)
trap 'rm -f "$ENVFILE"' EXIT
# The KEY="value" lines below must sit BEFORE `python3 -c`, not after it —
# a `command \` continuation followed by `KEY=val \` lines makes those lines
# ARGV to the command that precedes them, not environment assignments, the
# moment they come after it. Review fix, 2026-09-16: they used to trail the
# python3 call, so `os.environ.get(k, "")` never saw them and every key
# not already exported by `set -a; . ./.env` (INGEST_BUCKET is never set in
# .env — it's computed into this script's own $BUCKET above) shipped empty,
# and the next deploy's whole-environment REPLACE would have wiped it.
INGEST_BUCKET="$BUCKET" \
APP_PASSWORD="$APP_PASSWORD" \
ATTIO_API_KEY="$ATTIO_API_KEY" \
OPENROUTER_API_KEY="${OPENROUTER_API_KEY:-}" \
OPENROUTER_MODEL="${OPENROUTER_MODEL:-qwen/qwen3.7-flash}" \
INSTANTLY_API_KEY="${INSTANTLY_API_KEY:-}" \
WEBHOOK_SECRET="${WEBHOOK_SECRET:-}" \
SMARTLEAD_API_KEY="${SMARTLEAD_API_KEY:-}" \
SMARTLEAD_WEBHOOK_SECRET="${SMARTLEAD_WEBHOOK_SECRET:-}" \
SLACK_WEBHOOK_URL="${SLACK_WEBHOOK_URL:-}" \
SLACK_BOT_TOKEN="${SLACK_BOT_TOKEN:-}" \
SLACK_ALERTS_CHANNEL="${SLACK_ALERTS_CHANNEL:-}" \
TYPESAFE_API_KEY="${TYPESAFE_API_KEY:-}" \
SENDING_PROVIDER="${SENDING_PROVIDER:-instantly}" \
python3 -c '
import json, os, sys
keys = ["INGEST_BUCKET", "APP_PASSWORD", "ATTIO_API_KEY", "OPENROUTER_API_KEY",
        "OPENROUTER_MODEL", "INSTANTLY_API_KEY", "WEBHOOK_SECRET",
        "SMARTLEAD_API_KEY", "SMARTLEAD_WEBHOOK_SECRET", "SLACK_WEBHOOK_URL",
        "SLACK_BOT_TOKEN", "SLACK_ALERTS_CHANNEL", "TYPESAFE_API_KEY", "SENDING_PROVIDER"]
out = {k: os.environ.get(k, "") for k in keys}
json.dump({"Variables": out}, sys.stdout)
' > "$ENVFILE"

if aws lambda get-function --function-name "$FUNCTION" --region "$REGION" >/dev/null 2>&1; then
  echo "updating function"
  aws lambda update-function-code --function-name "$FUNCTION" --region "$REGION" \
    --zip-file fileb:///tmp/gtm-ingest.zip >/dev/null
  aws lambda wait function-updated --function-name "$FUNCTION" --region "$REGION"
  aws lambda update-function-configuration --function-name "$FUNCTION" --region "$REGION" \
    --timeout 900 --memory-size 2048 --environment "file://$ENVFILE" >/dev/null
else
  echo "creating function"
  # 2 GB because preload holds ~21k companies + 37k people in memory; 15 min
  # because a full run is ~3 and we want headroom, not a cliff.
  aws lambda create-function --function-name "$FUNCTION" --region "$REGION" \
    --runtime python3.12 --handler lambda_handler.handler \
    --role "arn:aws:iam::$ACCOUNT:role/$ROLE" \
    --timeout 900 --memory-size 2048 \
    --zip-file fileb:///tmp/gtm-ingest.zip --environment "file://$ENVFILE" >/dev/null
fi
aws lambda wait function-updated --function-name "$FUNCTION" --region "$REGION"

# ── function URL ─────────────────────────────────────────────────────────────
if ! aws lambda get-function-url-config --function-name "$FUNCTION" --region "$REGION" >/dev/null 2>&1; then
  # Auth is the shared password in the x-auth header, checked in the handler —
  # AWS_IAM here would mean signing requests from the browser.
  aws lambda create-function-url-config --function-name "$FUNCTION" --region "$REGION" \
    --auth-type NONE >/dev/null
  aws lambda add-permission --function-name "$FUNCTION" --region "$REGION" \
    --statement-id public-url --action lambda:InvokeFunctionUrl \
    --principal '*' --function-url-auth-type NONE >/dev/null
fi

URL=$(aws lambda get-function-url-config --function-name "$FUNCTION" --region "$REGION" \
      --query FunctionUrl --output text)
rm -rf "$BUILD" /tmp/gtm-ingest.zip
echo
echo "deployed: $URL"
echo "set NEXT_PUBLIC_API_URL / VITE_API_URL to that in the frontend."
