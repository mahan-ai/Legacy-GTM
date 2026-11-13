"""Synthetic proof for loop item 3: invoke the ingest Lambda with a Smartlead
EMAIL_REPLY on a riverwell/ campaign and report what happened.

  python3 loops/riverwell-sellers-v1/synth_reply.py dev|prod human|ooo --sha FULL_SHA [--campaign NAME]

Refuses unless the Lambda's GTM_COMMIT is exactly --sha. Reads the webhook
token from the Lambda's own configuration and never prints it. For `human`
it then finds the card in the alerts channel by this run's marker and prints
its Slack ts; for `ooo` it shows no message carries the marker.
"""
import argparse, hashlib, hmac, json, os, subprocess, sys, tempfile, time, urllib.parse, urllib.request

REPLIES = {
    "human": "SYNTHETIC TEST ({marker}) from the riverwell-sellers-v1 loop, item 3. Yes, send me more on how the licence works. Thursday afternoon is open for a call.",
    "ooo": "I am out of the office until Monday 23 November with limited access to email and will reply on my return. ({marker})",
}


def aws(*args):
    out = subprocess.run(["aws", *args, "--region", "us-east-1", "--output", "json"], capture_output=True, text=True)
    if out.returncode:
        sys.exit("aws failed: " + out.stderr[-300:])
    return json.loads(out.stdout or "{}")


def slack(method, token, **params):
    req = urllib.request.Request(f"https://slack.com/api/{method}?" + urllib.parse.urlencode(params),
                                 headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("env", choices=["dev", "prod"])
    p.add_argument("kind", choices=list(REPLIES))
    p.add_argument("--sha", required=True)
    p.add_argument("--campaign", default="riverwell/sellers")
    a = p.parse_args()
    fn = "gtm-ingest" + ("-dev" if a.env == "dev" else "")
    env = aws("lambda", "get-function-configuration", "--function-name", fn)["Environment"]["Variables"]
    print(f"{fn} GTM_COMMIT = {env.get('GTM_COMMIT')}")
    if env.get("GTM_COMMIT") != a.sha:
        sys.exit(f"REFUSED: {fn} does not run {a.sha}")
    channel = env.get("SLACK_ALERTS_CHANNEL", "")
    print(f"alerts channel {channel or '(none)'} · Jev installed: {bool(env.get('TYPESAFE_API_KEY'))} · "
          f"dev fixtures: {env.get('DEV_FIXTURES', '')!r} · smartlead signing secret set: {bool(env.get('SMARTLEAD_WEBHOOK_SECRET'))}")
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    marker = f"rwtest-{a.env}-{a.kind}-{stamp}"
    text = REPLIES[a.kind].format(marker=marker)
    lead = f"rw-synthetic-{a.kind}-{stamp}@example.com"
    now = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    payload = {
        "event_id": marker, "event_type": "EMAIL_REPLY", "event_timestamp": now, "time_replied": now,
        "stats_id": f"synth-{stamp}", "sl_email_lead_id": "0", "sl_email_lead_map_id": "0",
        "sl_lead_email": lead, "sl_senders_mailbox": "luka@naironapp.com", "from_email": "luka@naironapp.com",
        "to_email": lead, "to_name": "Synthetic Tester", "cc_emails": "[]", "subject": "Re: synthetic test",
        "campaign_id": "0", "campaign_name": a.campaign, "campaign_status": "DRAFTED", "sequence_number": "1",
        "message_id": f"<{marker}@example.com>", "reply_body": f"<p>{text}</p>", "preview_text": text,
        "reply_message": {"message_id": f"<{marker}@example.com>", "html": f"<p>{text}</p>", "text": text, "time": now},
        "reply_source": "SYNTHETIC",
        "leadCorrespondence": {"targetLeadEmail": lead, "replyReceivedFrom": lead},
    }
    body = json.dumps(payload)
    headers = {"content-type": "application/json", "x-request-id": marker}
    if env.get("SMARTLEAD_WEBHOOK_SECRET"):
        headers["x-smartlead-signature"] = hmac.new(env["SMARTLEAD_WEBHOOK_SECRET"].encode(), body.encode(),
                                                    hashlib.sha256).hexdigest()
    event = {"requestContext": {"http": {"method": "POST", "path": "/webhook/smartlead"}},
             "queryStringParameters": {"k": env.get("WEBHOOK_SECRET", "")}, "headers": headers, "body": body}
    with tempfile.TemporaryDirectory() as d:
        ev, out = os.path.join(d, "event.json"), os.path.join(d, "out.json")
        json.dump(event, open(ev, "w"))
        meta = aws("lambda", "invoke", "--function-name", fn, "--cli-binary-format", "raw-in-base64-out",
                   "--payload", f"file://{ev}", out)
        answer = json.load(open(out))
    result = json.loads(answer.get("body") or "{}")
    keep = {k: result.get(k) for k in ("ok", "ignored", "foreign_campaign", "foreign_reply", "slack_sent", "reply_class",
                                       "duplicate", "error") if k in result}
    print(f"invoke: lambda status {meta.get('StatusCode')}, http {answer.get('statusCode')}, marker {marker}")
    print("result: " + json.dumps(keep))
    token = os.environ.get("SLACK_BOT_TOKEN", "")
    if not (token and channel):
        print("no local SLACK_BOT_TOKEN or no channel on the Lambda: cannot read the channel back")
        return
    time.sleep(4)
    hist = slack("conversations.history", token, channel=channel, limit=30)
    if not hist.get("ok"):
        print(f"slack history failed: {hist.get('error')}")
        return
    hits = [m for m in hist.get("messages", []) if marker in json.dumps(m)]
    if hits:
        m = hits[0]
        header = next((b["text"]["text"] for b in m.get("blocks", []) if b.get("type") == "header"), "")
        print(f"SLACK: 1 card with marker {marker} in {channel}: ts {m['ts']} · header {header!r}"
              if len(hits) == 1 else f"SLACK: {len(hits)} cards carry the marker: {[h['ts'] for h in hits]}")
    else:
        print(f"SLACK: no message in {channel} carries marker {marker} (last {len(hist.get('messages', []))} read)")


if __name__ == "__main__":
    main()
