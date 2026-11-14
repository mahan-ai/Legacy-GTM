#!/usr/bin/env bash
#
# The public front door for webhooks, on AWS (Luka 2026-11-13: "please make
# sure to use aws for any running of servers", then "API Gateway, webhooks
# only"). It replaces the Vercel proxy (gtm-ingest.vercel.app), which stopped
# existing on 2026-11-12 and failed every Smartlead delivery with 404.
#
# One API Gateway HTTP API, ONE route: POST /webhook/{source}. The request
# reaches the ingest Lambda in the event shape its handler already reads
# (payload format 2.0, the Function URL shape), raw body untouched, so the
# Lambda's own gates still decide: `?k=<WEBHOOK_SECRET>` first, then the
# Smartlead signature. No other route of the Lambda is reachable through it:
# the uploader, dispatch and job routes stay without a public address.
#
#   ./tools/ingest/deploy/webhook-gateway.sh            # dry: what exists, what it would make
#   ./tools/ingest/deploy/webhook-gateway.sh --apply    # make what is missing, print the base URL
#
# Safe to run twice: every piece is looked up before it is created. The
# webhook URL to paste into a vendor is <base>/webhook/<source>?k=<WEBHOOK_SECRET>;
# this script never prints the secret.
set -euo pipefail

REGION="${AWS_REGION:-us-east-1}"
NAME="gtm-webhooks"
FN="gtm-ingest"
ROUTE_KEY='POST /webhook/{source}'
SID="apigw-gtm-webhooks"
APPLY=0
[ "${1:-}" = "--apply" ] && APPLY=1

say() { if [ "$APPLY" = 1 ]; then echo "did: $*"; else echo "would: $*"; fi; }
none() { [ -z "$1" ] || [ "$1" = "None" ]; }

ACCT="$(aws sts get-caller-identity --query Account --output text)"
FN_ARN="arn:aws:lambda:$REGION:$ACCT:function:$FN"

API_ID="$(aws apigatewayv2 get-apis --region "$REGION" --query "Items[?Name=='$NAME'].ApiId | [0]" --output text)"
if none "$API_ID"; then
  say "create the HTTP API $NAME"
  [ "$APPLY" = 1 ] || { echo "would: add the Lambda integration, the route '$ROUTE_KEY', the \$default stage and the invoke permission"; echo "DRY RUN: nothing was created. Re-run with --apply."; exit 0; }
  API_ID="$(aws apigatewayv2 create-api --region "$REGION" --name "$NAME" --protocol-type HTTP \
    --description "Webhooks into $FN: POST /webhook/{source} only" --query ApiId --output text)"
fi

INT_ID="$(aws apigatewayv2 get-integrations --region "$REGION" --api-id "$API_ID" \
  --query "Items[?IntegrationUri=='$FN_ARN'].IntegrationId | [0]" --output text)"
if none "$INT_ID"; then
  say "add the Lambda integration ($FN, payload format 2.0)"
  [ "$APPLY" = 1 ] && INT_ID="$(aws apigatewayv2 create-integration --region "$REGION" --api-id "$API_ID" \
    --integration-type AWS_PROXY --integration-uri "$FN_ARN" --payload-format-version 2.0 \
    --timeout-in-millis 29000 --query IntegrationId --output text)"
fi

ROUTE_ID="$(aws apigatewayv2 get-routes --region "$REGION" --api-id "$API_ID" \
  --query "Items[?RouteKey=='$ROUTE_KEY'].RouteId | [0]" --output text)"
if none "$ROUTE_ID"; then
  say "add the route '$ROUTE_KEY'"
  [ "$APPLY" = 1 ] && aws apigatewayv2 create-route --region "$REGION" --api-id "$API_ID" \
    --route-key "$ROUTE_KEY" --target "integrations/$INT_ID" >/dev/null
fi

STAGE="$(aws apigatewayv2 get-stages --region "$REGION" --api-id "$API_ID" \
  --query "Items[?StageName=='\$default'].StageName | [0]" --output text)"
if none "$STAGE"; then
  say "add the \$default stage (auto-deploy, 20 requests a second, burst 40)"
  [ "$APPLY" = 1 ] && aws apigatewayv2 create-stage --region "$REGION" --api-id "$API_ID" \
    --stage-name '$default' --auto-deploy \
    --default-route-settings ThrottlingBurstLimit=40,ThrottlingRateLimit=20 >/dev/null
fi

if ! aws lambda get-policy --region "$REGION" --function-name "$FN" --query Policy --output text 2>/dev/null | grep -q "\"$SID\""; then
  say "let this API (and only its webhook route) invoke $FN"
  [ "$APPLY" = 1 ] && aws lambda add-permission --region "$REGION" --function-name "$FN" \
    --statement-id "$SID" --action lambda:InvokeFunction --principal apigateway.amazonaws.com \
    --source-arn "arn:aws:execute-api:$REGION:$ACCT:$API_ID/*/POST/webhook/*" >/dev/null
fi

BASE="https://$API_ID.execute-api.$REGION.amazonaws.com"
echo "routes: $(aws apigatewayv2 get-routes --region "$REGION" --api-id "$API_ID" --query 'Items[].RouteKey' --output text)"
echo "base URL: $BASE"
echo "webhook URL shape: $BASE/webhook/smartlead?k=<WEBHOOK_SECRET>"
[ "$APPLY" = 1 ] || echo "DRY RUN: nothing was created. Re-run with --apply."
