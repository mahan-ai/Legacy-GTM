#!/bin/bash
# PROBE-0 line 4: list webhook-seen reply markers per probe seed (read-only)
cd /Users/lukaeric/.superset/projects/gtm-hub-live && set -a && . ./.env && set +a
BK=gtm-hub-ingest-$(aws sts get-caller-identity --query Account --output text)
for pair in "pp-g 4241510" "pp-m 4241513" "lp-g 4241519" "ctl-g 4241519" "lp-m 4241523" "ctl-m 4241523" "probe1 4241506"; do
  set -- $pair
  if [ "$1" = probe1 ]; then e="lukaeric+e2e-probe1@naironapp.com"; else e="lukaeric+e2e-d0-$1@naironapp.com"; fi
  q=$(python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1],safe=""))' "$e")
  for origin in webhook inbox; do
    out=$(aws s3api list-objects-v2 --bucket $BK --prefix "webhook-seen/reply-t%3A${origin}%3A${q}%3A$2" --query 'Contents[].[Key,LastModified]' --output text 2>&1)
    [ "$out" = "None" ] && out="(none)"
    echo "$1 $2 $origin: $out"
  done
done
