"""Riverwell's sending domains forward to riverwelldata.com (Luka 2026-11-13).

Each sending domain is a Cloudflare zone whose web root is a placeholder
(`A 192.0.2.1`, proxied) behind one redirect ruleset (the fleet's
`http_request_dynamic_redirect` rules, one per host: apex and www). This
changes only where those rules point. It never reads or writes a DNS record:
MX, SPF, DKIM and DMARC are not in a ruleset.

  python3 -m tools.riverwell.redirects            # dry: where each domain points now
  python3 -m tools.riverwell.redirects --apply    # point them at riverwelldata.com, read back
  python3 -m tools.riverwell.redirects check      # curl every host, read-only
  python3 -m tools.riverwell.redirects --selftest
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

RUNS = Path(__file__).resolve().parent / "runs"
TARGET = "https://riverwelldata.com"
# riverwell/buyers' domain, the two already on riverwell/sellers, and the eight
# whose mailboxes moved to the seller campaigns on 2026-11-13 (sellers_setup.py).
DOMAINS = ("naironpartners.com", "nairongroup.com", "naironglobal.com",
           "naironapp.com", "naironbase.com", "naironco.com", "naironhub.com",
           "naironinc.com", "naironnetwork.com", "naironstudio.com", "naironsystems.com",
           # Every other mailbox domain, 2026-11-16 (Luka: "ALL emails will be used for riverwell. no more
           # nairon pm outreach"); getnairon.com stays out (pulled for spam, not a Riverwell sender).
           "naironbridge.com", "naironconnect.com", "naironcrew.com", "nairondesk.com", "naironedge.com",
           "naironflow.com", "naironhouse.com", "naironhq.com", "naironops.com", "naironpath.com",
           "naironpoint.com", "naironscale.com", "naironsquad.com", "naironteam.com", "naironteams.com",
           "naironwave.com", "naironworks.com")
# What a rule may carry on a write; Cloudflare's own fields (version, last_updated) are refused.
RULE_KEYS = ("id", "ref", "description", "expression", "action", "action_parameters", "enabled")


def rule_target(rule: dict) -> str | None:
    if rule.get("action") != "redirect":
        return None
    return (((rule.get("action_parameters") or {}).get("from_value") or {}).get("target_url") or {}).get("value")


def retarget(rules: list[dict], target: str = TARGET) -> tuple[list[dict], int]:
    """(the rules to write, how many changed). Only a redirect rule's target
    URL changes; its host match, status code and everything else stay."""
    out, changed = [], 0
    for rule in rules:
        new = {k: copy.deepcopy(rule[k]) for k in RULE_KEYS if k in rule}
        if rule_target(rule) is not None and rule_target(rule) != target:
            new["action_parameters"]["from_value"]["target_url"]["value"] = target
            if "description" in new:
                new["description"] = f"riverwell: redirect to {target}"
            changed += 1
        out.append(new)
    return out, changed


def put_rules(cf, zone_id: str, rules: list[dict]) -> None:
    """The entry point takes the rules alone: fleet_order's own
    `put_redirect_ruleset` also sends `kind` and `phase`, which Cloudflare
    refuses on this route (400 'unknown field "kind"', live 2026-11-13)."""
    from tools.ingest.fleet_order import REDIRECT_PHASE
    cf._request("PUT", f"/zones/{zone_id}/rulesets/phases/{REDIRECT_PHASE}/entrypoint", body={"rules": rules})


def run(cf, apply: bool) -> list[dict]:
    rows = []
    for domain in DOMAINS:
        row = {"domain": domain, "before": [], "after": [], "result": ""}
        zone = cf.get_zone(domain)
        if not zone:
            row["result"] = "error:no_zone"
            rows.append(row)
            continue
        ruleset = cf.get_redirect_ruleset(zone["id"])
        rules = (ruleset or {}).get("rules") or []
        row["before"] = [f"{r.get('expression')} -> {rule_target(r)}" for r in rules]
        new_rules, changed = retarget(rules)
        if not any(rule_target(r) is not None for r in rules):
            row["result"] = "error:no_redirect_rule"
        elif not changed:
            row["result"] = "already"
        elif not apply:
            row["result"] = f"dry:would_change_{changed}_rules"
        else:
            put_rules(cf, zone["id"], new_rules)
            after = (cf.get_redirect_ruleset(zone["id"]) or {}).get("rules") or []
            row["after"] = [f"{r.get('expression')} -> {rule_target(r)}" for r in after]
            ok = len(after) == len(rules) and all(rule_target(r) in (None, TARGET) for r in after)
            row["result"] = f"changed_{changed}_rules" if ok else "error:readback_mismatch"
        rows.append(row)
    return rows


def curl_head(url: str) -> str:
    out = subprocess.run(["curl", "-sI", "--max-time", "15", url], capture_output=True, text=True).stdout
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    status = lines[0] if lines else "no answer"
    location = next((line.split(":", 1)[1].strip() for line in lines if line.lower().startswith("location:")), "")
    return f"{status} -> {location}" if location else status


def check() -> list[dict]:
    rows = []
    for domain in DOMAINS:
        for url in (f"https://{domain}", f"https://www.{domain}", f"http://{domain}"):
            answer = curl_head(url)
            ok = " 301" in answer.split("->")[0] and answer.rstrip("/").endswith(TARGET)
            rows.append({"url": url, "answer": answer, "ok": ok})
    return rows


def write_report(label: str, body: dict) -> Path:
    RUNS.mkdir(parents=True, exist_ok=True)
    out = RUNS / f"{dt.datetime.now().strftime('%Y-%m-%d-%H%M%S')}-redirects-{label}.json"
    out.write_text(json.dumps({"label": f"redirects-{label}", **body}, indent=1), encoding="utf-8")
    return out


def selftest() -> int:
    failures: list[str] = []

    def ok(name: str, cond: bool) -> None:
        print(("  ok   " if cond else "  FAIL ") + name)
        if not cond:
            failures.append(name)

    def rule(host: str, to: str) -> dict:
        return {"id": "r-" + host, "ref": f"fleet-order-redirect-{host}", "version": "3", "last_updated": "x",
                "description": f"fleet_order: redirect {host} to {to}", "expression": f'http.host eq "{host}"',
                "action": "redirect", "enabled": True,
                "action_parameters": {"from_value": {"target_url": {"value": to}, "status_code": 301,
                                                     "preserve_query_string": True}}}
    rules = [rule("naironapp.com", "https://naironai.com"), rule("www.naironapp.com", "https://naironai.com"),
             {"id": "other", "action": "rewrite", "expression": "true", "version": "1"}]
    new, changed = retarget(rules)
    ok("both redirect rules change, the other rule does not", changed == 2 and new[2] == {
        "id": "other", "expression": "true", "action": "rewrite"})
    ok("only the target moves: host match, 301 and query string stay",
       all(rule_target(r) == TARGET and r["expression"] == o["expression"]
           and r["action_parameters"]["from_value"]["status_code"] == 301
           and r["action_parameters"]["from_value"]["preserve_query_string"] is True
           for r, o in zip(new[:2], rules[:2])))
    ok("Cloudflare's own fields are never sent back", not any("version" in r or "last_updated" in r for r in new))
    ok("the input rules are not mutated", rule_target(rules[0]) == "https://naironai.com")
    ok("a second run changes nothing", retarget(new)[1] == 0)
    ok("28 domains: every mailbox domain but getnairon.com (2026-11-16)",
       len(DOMAINS) == 28 and len(set(DOMAINS)) == 28 and "naironpartners.com" in DOMAINS
       and "getnairon.com" not in DOMAINS)
    from tools.riverwell import sellers_setup
    ok("every seller-pool domain is on the list",
       set(sellers_setup.SELLER_DOMAINS + sellers_setup.MOVED_DOMAINS) <= set(DOMAINS))

    class FakeCF:
        def __init__(self):
            self.zones = {d: [rule(d, "https://naironai.com"), rule("www." + d, "https://naironai.com")]
                          for d in DOMAINS}
            self.puts = []

        def get_zone(self, name):
            return {"id": "z-" + name} if name in self.zones else None

        def get_redirect_ruleset(self, zone_id):
            return {"name": "fleet_order redirects", "rules": self.zones[zone_id[2:]]}

        def _request(self, method, path, *, body=None, params=None):
            zone_id = path.split("/")[2]
            assert method == "PUT" and path.endswith("/http_request_dynamic_redirect/entrypoint")
            assert set(body) == {"rules"}, "the entry point takes the rules alone"
            self.puts.append(zone_id)
            self.zones[zone_id[2:]] = body["rules"]

    cf = FakeCF()
    dry = run(cf, apply=False)
    ok("dry run writes nothing and names every change",
       not cf.puts and all(r["result"] == "dry:would_change_2_rules" for r in dry))
    done = run(cf, apply=True)
    ok("apply changes every domain, each read back",
       len(cf.puts) == len(DOMAINS) and all(r["result"] == "changed_2_rules" and TARGET in r["after"][0] for r in done))
    ok("a second apply is a no-op", all(r["result"] == "already" for r in run(cf, apply=True)) and len(cf.puts) == len(DOMAINS))
    print(f"\n{'FAILED: ' + str(len(failures)) if failures else 'all redirects checks passed'}")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="tools.riverwell.redirects")
    p.add_argument("cmd", nargs="?", choices=["check"])
    p.add_argument("--apply", action="store_true")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.cmd == "check":
        rows = check()
        for r in rows:
            print(f"{'ok  ' if r['ok'] else 'FAIL'} {r['url']:34} {r['answer']}")
        good = sum(1 for r in rows if r["ok"])
        print(f"{good} of {len(rows)} hosts answer 301 -> {TARGET}")
        print(f"report: {write_report('check', {'rows': rows})}")
        return 0 if good == len(rows) else 1
    from tools.ingest.fleet_order import CloudflareClient
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "")
    if not token:
        sys.exit("CLOUDFLARE_API_TOKEN is not set")
    rows = run(CloudflareClient(token, os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")), a.apply)
    for r in rows:
        print(f"{r['domain']:22} {r['result']:28} {'; '.join(r['after'] or r['before'])}")
    print(f"report: {write_report('apply' if a.apply else 'dry', {'rows': rows})}")
    if not a.apply:
        print("DRY RUN: nothing was changed. Re-run with --apply.")
    return 1 if any(r["result"].startswith("error") for r in rows) else 0


if __name__ == "__main__":
    from tools import observe
    sys.exit(observe.run(main, tool="riverwell.redirects"))
