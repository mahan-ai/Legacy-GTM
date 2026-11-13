"""Hand-deliver a REAL reply Smartlead recorded to the ingest Lambda (loop item 7).

Used on 2026-11-13 because the webhook proxy (gtm-ingest.vercel.app) answered
DEPLOYMENT_NOT_FOUND, so Smartlead's own EMAIL_REPLY delivery failed with 404.
This reads the lead's latest REPLY from Smartlead's message history and hands
it to the Lambda in the webhook's shape. It proves every step after the proxy;
it does NOT prove the proxy.

  PYTHONPATH=. python3 loops/riverwell-sellers-v1/replay_reply.py prod --sha FULL_SHA --lead EMAIL [--campaign NAME]
"""
import argparse, html, json, os, re, subprocess, sys, tempfile

from tools.ingest import provider
from tools.riverwell.outreach import history_items


def aws(*args):
    out = subprocess.run(["aws", *args, "--region", "us-east-1", "--output", "json"], capture_output=True, text=True)
    if out.returncode:
        sys.exit("aws failed: " + out.stderr[-300:])
    return json.loads(out.stdout or "{}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("env", choices=["dev", "prod"])
    p.add_argument("--sha", required=True)
    p.add_argument("--lead", required=True)
    p.add_argument("--campaign", default="riverwell/dev-sellers")
    a = p.parse_args()
    fn = "gtm-ingest" + ("-dev" if a.env == "dev" else "")
    env = aws("lambda", "get-function-configuration", "--function-name", fn)["Environment"]["Variables"]
    print(f"{fn} GTM_COMMIT = {env.get('GTM_COMMIT')}")
    if env.get("GTM_COMMIT") != a.sha:
        sys.exit(f"REFUSED: {fn} does not run {a.sha}")
    sl = provider.get(dry_run=True, name="smartlead")
    cid = next(c.id for c in sl.campaigns() if c.name == a.campaign)
    rows = sl._request("GET", f"/campaigns/{cid}/leads", params={"limit": 100, "offset": 0})
    rows = rows if isinstance(rows, list) else (rows or {}).get("data") or []
    row = next(r for r in rows if (r.get("lead") or r).get("email") == a.lead)
    lead = row.get("lead") or row
    items = history_items(sl, cid, str(lead["id"]))
    replies = sorted((i for i in items if str(i.get("type")).upper() == "REPLY"), key=lambda i: str(i.get("time")))
    if not replies:
        sys.exit(f"Smartlead has no REPLY recorded for {a.lead} in {a.campaign}")
    r = replies[-1]
    body = r.get("email_body") or ""
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body))).strip()
    link = f"https://app.smartlead.ai/app/master-inbox?leadMap={row.get('campaign_lead_map_id')}"
    payload = {
        "event_id": f"replay-{r.get('stats_id')}", "event_type": "EMAIL_REPLY", "event_timestamp": r.get("time"),
        "time_replied": r.get("time"), "stats_id": r.get("stats_id"), "sl_email_lead_id": str(lead["id"]),
        "sl_email_lead_map_id": str(row.get("campaign_lead_map_id")), "sl_lead_email": a.lead,
        "sl_senders_mailbox": r.get("to"), "from_email": r.get("to"), "to_email": a.lead,
        "to_name": f"{lead.get('first_name', '')} {lead.get('last_name', '')}".strip(), "cc_emails": "[]",
        "subject": r.get("subject") or "", "campaign_id": str(cid), "campaign_name": a.campaign,
        "campaign_status": "ACTIVE", "sequence_number": "1", "message_id": r.get("message_id"),
        "reply_body": body, "preview_text": text[:200],
        "reply_message": {"message_id": r.get("message_id"), "html": body, "text": text, "time": r.get("time")},
        "reply_source": "HAND_REPLAY (webhook proxy down)",
        "leadCorrespondence": {"targetLeadEmail": a.lead, "replyReceivedFrom": a.lead},
        "app_url": link, "ui_master_inbox_link": link,
    }
    print(f"Smartlead's record: REPLY at {r.get('time')} from {a.lead} to {r.get('to')}, {len(text)} characters")
    raw = json.dumps(payload)
    event = {"requestContext": {"http": {"method": "POST", "path": "/webhook/smartlead"}},
             "queryStringParameters": {"k": env.get("WEBHOOK_SECRET", "")},
             "headers": {"content-type": "application/json", "x-request-id": payload["event_id"]}, "body": raw}
    with tempfile.TemporaryDirectory() as d:
        ev, out = os.path.join(d, "event.json"), os.path.join(d, "out.json")
        json.dump(event, open(ev, "w"))
        meta = aws("lambda", "invoke", "--function-name", fn, "--cli-binary-format", "raw-in-base64-out",
                   "--payload", f"file://{ev}", out)
        answer = json.load(open(out))
    result = json.loads(answer.get("body") or "{}")
    cls = result.get("reply_class") or {}
    print(f"invoke: lambda status {meta.get('StatusCode')}, http {answer.get('statusCode')}")
    print("result: " + json.dumps({k: result.get(k) for k in ("ok", "ignored", "foreign_campaign", "foreign_reply",
                                                                "slack_sent", "duplicate", "error") if k in result})
          + f" · Jev {cls.get('type')} {cls.get('confidence')}")


if __name__ == "__main__":
    main()
