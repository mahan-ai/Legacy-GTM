"""
tools/ingest/fleet_order.py — one ledgered, dry-run-by-default command for
ordering a batch of sending domains and mailboxes, replacing the manual
2026-09-17 pilot steps (context/process/decisions.md; the pilot's own run
reports are `tools/ingest/runs/2026-09-17-cloudflare-pilot-*.json`,
`-inboxkit-pilot-order*.json`, and `2026-09-18-pilot-dmarc-none.json`).

Eight stages, one ledger row per DOMAIN at every stage (a domain's mailboxes
ride inside its own `buy`/`await` calls rather than getting their own row —
InboxKit's own `mailboxes/buy` and `mailboxes/list` are already domain-batched):

    check     Cloudflare Registrar `domain-check` — is each domain
              registrable. ALWAYS runs live, read-only, regardless of
              `--apply` (this is the one stage this module's own report was
              proven against the real API for — see the CLAUDE.md section).
    register  Cloudflare Registrar `registrations` — buys the domain
              ($10.46, WHOIS redaction on, auto-renew on). Idempotent: a
              domain whose zone already exists is never re-registered
              (registrations are NON-REFUNDABLE). `--apply` only.
    zone      Waits for the zone to go active, creates the placeholder
              `A 192.0.2.1` on apex + www, and the 301 redirect ruleset.
              Idempotent: skips any record/rule that already exists.
              `--apply` only for the writes; the reads (zone status,
              existing records/rules) always run so a dry run can preview
              exactly what would be created.
    token     Extends the InboxKit-scoped DNS token
              (`CLOUDFLARE_INBOXKIT_TOKEN`) to cover the new zones, or mints
              a replacement if the update path is unavailable. `--apply`
              only for the write.
    connect   InboxKit `cloudflare-domains/connect` in `user_cloudflare`
              mode with the scoped token. Idempotent: a domain InboxKit
              already lists as connected is skipped.
    buy       InboxKit `mailboxes/buy`, `use_wallet_balance: true`. Checks
              the wallet balance FIRST (`3 credits * mailboxes needed`) and
              stops the whole stage `order:insufficient_credits` before
              placing a single order if it's short. Idempotent: a domain
              whose planned mailboxes already exist is skipped. `--apply`
              only.
    await     Polls `mailboxes/list` until every ordered mailbox is
              `active`, up to `--wait-minutes` (default 0 = one check, no
              waiting). `--apply` only.
    dmarc     Softens `_dmarc.<domain>`'s TXT record from InboxKit's default
              policy to `p=none`, keeping every other tag (rua, ruf, pct,
              ...) verbatim. Idempotent: a record already at `p=none` is
              left alone. `--apply` only.

Dry run is the default EVERYWHERE except `check` (a real, read-only,
free API call) — every other stage prints what it would do and touches
nothing. This module NEVER writes to Instantly or Smartlead; it stops once
mailboxes exist and DMARC is softened, matching `tools/ingest/CLAUDE.md`'s
own boundary (the next tool in the chain is `inboxkit_export.py`, which
turns a bought fleet into `fleet.py`'s own credentials CSV).

Environment (`.env` at the repo root, sourced by the SHELL before this
runs — `set -a && . ./.env && set +a`, exactly `campaign_reconcile.py` and
every other module in this package; nothing here parses `.env` itself):
`CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_INBOXKIT_TOKEN`,
`INBOXKIT_API_KEY`. A credential is never printed, logged, or written to a
run report — only a freshly minted Cloudflare token is ever printed, once,
to stdout, and only under `--apply` (see `stage_token`).

────────────────────────────────────────────────── certain vs. assumed
Confirmed against the LIVE Cloudflare API by this package's own `check`
run (see the CLAUDE.md section for the actual output) and against
developers.cloudflare.com / docs.inboxkit.com (fetched 2026-09-18):

  * `POST /accounts/{id}/registrar/domain-check` — request/response shape,
    including the `reason` enum on `registrable: false`.
  * `POST /accounts/{id}/registrar/registrations` — `{domain_name,
    auto_renew, privacy_mode}`; response is a `WorkflowStatus` whose
    `result.state` can be `'succeeded'` OR `'failed'` even though the HTTP
    envelope's own `success` is `true` — the pilot's FIRST attempt hit
    exactly this (`tools/ingest/runs/2026-09-17-cloudflare-pilot-domains.json`,
    `billing_quote_failed`), so `stage_register` checks `result.state`,
    never just the envelope.
  * `GET /zones?name=`, `GET/POST/PUT /zones/{id}/dns_records[/{id}]` —
    standard, unchanged Cloudflare v4 shapes.
  * `POST /zones/{id}/rulesets` (create) vs.
    `PUT /zones/{id}/rulesets/phases/{phase}/entrypoint` (update) for the
    `http_request_dynamic_redirect` phase — confirmed via
    developers.cloudflare.com/rules/url-forwarding/single-redirects/create-api/.
  * `GET/POST/PUT /accounts/{id}/tokens[/{id}]` — confirmed via
    developers.cloudflare.com/api/resources/accounts/subresources/tokens/.
  * InboxKit `POST /v1/api/cloudflare-domains/connect`, `GET
    /v1/api/cloudflare-domains/list`, `POST /v1/api/mailboxes/buy`, `GET
    /v1/api/billing/wallet` — all confirmed against docs.inboxkit.com
    (fetched 2026-09-18); `credits_per_google_mailbox` /
    `credits_per_ms_outlook_mailbox` were both `3` on the pilot's own
    account response (`tools/ingest/runs/2026-09-17-inboxkit-pilot-order.json`),
    matching this module's flat `CREDITS_PER_MAILBOX = 3`.
  * `rewrite_dmarc_policy` reproduces the pilot's own recorded before/after
    strings EXACTLY (`tools/ingest/runs/2026-09-18-pilot-dmarc-none.json`) —
    see `test_fleet_order.py`.

ASSUMED / UNVERIFIED against a live call (never exercised with `--apply`,
per this task's own hard rule — an agent must never run this module with
`--apply`):

  * The exact redirect-rule JSON body (`build_redirect_rules`). The pilot's
    own recorded redirect run report
    (`tools/ingest/runs/2026-09-17-cloudflare-pilot-redirects.json`) holds
    only booleans (whether the apex/www A records and "redirect_rule"
    existed afterward) — the REQUEST body actually sent that day was never
    captured anywhere in this repo. This module's rule body is built from
    Cloudflare's own documented worked example instead
    (`action: redirect`, `action_parameters.from_value.target_url.value`,
    `status_code: 301`), one rule per host (`http.host eq "<host>"`) so a
    single rule per host already covers both http:// and https:// once the
    record is proxied — never live-tested.
  * `_dns_policy_for_zones` (minting a brand-new scoped token) uses
    PLACEHOLDER permission-group ids — a real mint needs `GET
    /accounts/{id}/tokens/permission_groups` first to resolve "DNS Write"
    and "Zone Read" to this account's actual ids, which was never done.
  * Whether `PUT /accounts/{id}/tokens/{id}` truly MERGES or REPLACES the
    resources map is confirmed by the docs to be a full replace (the caller
    must resend every policy) — `merge_token_zone_resources` reads the
    existing policies first and resends them plus the new zones for exactly
    this reason, but was never proven against the live pilot token.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from .inboxkit_export import InboxKitClient as _BaseInboxKitClient
from .inboxkit_export import InboxKitError
from .ledger import Ledger
from .reasons import ORDER_FLAGS, ORDER_REASONS, ORDER_STAGES
from .report import now_iso, write_report

TOOL = "ingest"

CF_BASE = "https://api.cloudflare.com/client/v4"
IK_BASE = "https://api.inboxkit.com"
REDIRECT_PHASE = "http_request_dynamic_redirect"
DEFAULT_WORKSPACE = "da5d0fb6-a59d-433a-915f-28a44e56f5b6"
USER_AGENT = "gtm-hub-dispatch/1.0"  # same literal smartlead.py/heyreach.py/inboxkit_export.py send

PLACEHOLDER_IP = "192.0.2.1"
REGISTER_COST_USD = 10.46
CREDITS_PER_MAILBOX = 3       # both credits_per_google_mailbox and
                               # credits_per_ms_outlook_mailbox were 3 on the
                               # pilot's own account response
MAILBOX_CAP = 5               # InboxKit's own per-domain cap for GOOGLE/MICROSOFT
POLL_INTERVAL_SECONDS = 30

USERNAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?$")

COLUMNS = ("domain", "platform", "registrable", "registered", "zone",
           "redirect", "token", "connected", "bought", "active", "dmarc")


# ══════════════════════════════════════════════════════════════ env

def load_env() -> dict:
    """Reads the four vendor keys straight off `os.environ` — same posture
    as `inboxkit_export.py`: the SHELL sources `.env`
    (`set -a && . ./.env && set +a`), nothing here parses it. Never logs,
    prints, or returns these wrapped in anything that could reach a report."""
    return {
        "cloudflare_account_id": os.environ.get("CLOUDFLARE_ACCOUNT_ID", ""),
        "cloudflare_api_token": os.environ.get("CLOUDFLARE_API_TOKEN", ""),
        "cloudflare_inboxkit_token": os.environ.get("CLOUDFLARE_INBOXKIT_TOKEN", ""),
        "inboxkit_api_key": os.environ.get("INBOXKIT_API_KEY", ""),
    }


# ══════════════════════════════════════════════════════════════ plan validation (pure)

def validate_plan(plan: dict) -> list[str]:
    """PURE: every problem with a plan, as human-readable strings — empty
    means the plan is usable. Never raises on a malformed plan (a missing
    key, a wrong type); it names the problem instead, mirroring
    `fleet.read_credentials`'s own `header_problems` posture."""
    problems: list[str] = []
    if not isinstance(plan, dict):
        return ["plan must be a JSON object"]

    batch = plan.get("batch")
    if not isinstance(batch, str) or not batch.strip():
        problems.append("plan.batch: missing or blank")

    redirect_to = plan.get("redirect_to")
    if not isinstance(redirect_to, str) or not redirect_to.startswith(("http://", "https://")):
        problems.append("plan.redirect_to: must be an http(s) URL")

    daily_limit = plan.get("daily_limit")
    if daily_limit is not None and not isinstance(daily_limit, int):
        problems.append("plan.daily_limit: must be an integer if present")

    domains = plan.get("domains")
    if not isinstance(domains, list) or not domains:
        problems.append("plan.domains: must be a non-empty list")
        return problems

    seen_domains: set[str] = set()
    for i, d in enumerate(domains):
        if not isinstance(d, dict):
            problems.append(f"domains[{i}]: must be an object")
            continue
        name = (d.get("name") or "").strip().lower()
        if not name:
            problems.append(f"domains[{i}]: missing name")
            continue
        if name in seen_domains:
            problems.append(f"domains[{i}] ({name}): duplicate domain in this plan")
        seen_domains.add(name)

        platform = d.get("platform")
        if platform not in ("google", "microsoft"):
            problems.append(f"{name}: platform must be 'google' or 'microsoft', got {platform!r}")

        mailboxes = d.get("mailboxes")
        if not isinstance(mailboxes, list) or not mailboxes:
            problems.append(f"{name}: needs at least one mailbox")
            mailboxes = []
        if len(mailboxes) > MAILBOX_CAP:
            problems.append(f"{name}: {len(mailboxes)} mailboxes exceeds InboxKit's "
                             f"{MAILBOX_CAP}-per-domain cap")

        seen_usernames: set[str] = set()
        for j, mb in enumerate(mailboxes):
            if not isinstance(mb, dict):
                problems.append(f"{name}.mailboxes[{j}]: must be an object")
                continue
            username = (mb.get("username") or "").strip().lower()
            if not username or not USERNAME_RE.match(username):
                problems.append(f"{name}.mailboxes[{j}]: username {mb.get('username')!r} "
                                 f"has invalid characters")
            elif username in seen_usernames:
                problems.append(f"{name}.mailboxes[{j}]: duplicate username {username!r} on {name}")
            seen_usernames.add(username)
            if not (mb.get("first_name") or "").strip():
                problems.append(f"{name}.mailboxes[{j}]: missing first_name")
            if not (mb.get("last_name") or "").strip():
                problems.append(f"{name}.mailboxes[{j}]: missing last_name")

    return problems


# ══════════════════════════════════════════════════════════════ dmarc (pure)

def dmarc_policy(value: str) -> str | None:
    """PURE: the DMARC TXT record's own `p=` tag value, or `None` if the
    record carries no `p` tag at all (malformed, or not actually DMARC)."""
    for tag in (value or "").split(";"):
        tag = tag.strip()
        if "=" not in tag:
            continue
        name, val = tag.split("=", 1)
        if name.strip() == "p":
            return val.strip()
    return None


def rewrite_dmarc_policy(value: str, policy: str = "none") -> str:
    """PURE. Splits the record on ';', rewrites ONLY the tag named exactly
    `p` (never `sp`, `fo`, or anything else that merely contains the letter
    p) to `p=<policy>`, and rejoins every tag with '; ' in its original
    order — every other tag (rua, ruf, pct, sp, adkim, aspf, v, ...) passes
    through byte-for-byte. Returns `value` unchanged if it carries no `p`
    tag at all (never rewrites blind). Reproduces the pilot's own recorded
    before/after strings exactly — see
    `tools/ingest/runs/2026-09-18-pilot-dmarc-none.json` and
    `test_fleet_order.py`."""
    tags = [t.strip() for t in (value or "").split(";") if t.strip()]
    out: list[str] = []
    found = False
    for tag in tags:
        if "=" not in tag:
            out.append(tag)
            continue
        name, _ = tag.split("=", 1)
        if name.strip() == "p":
            out.append(f"p={policy}")
            found = True
        else:
            out.append(tag)
    if not found:
        return value
    return "; ".join(out)


# ══════════════════════════════════════════════════════════════ zone/redirect (pure)

def apex_and_www(domain: str) -> tuple[str, str]:
    return domain, f"www.{domain}"


def missing_a_records(existing: list[dict], apex: str, www: str) -> list[str]:
    """PURE: which of `[apex, www]` have no `A` record yet, in that order."""
    present = {(r.get("name") or "").lower() for r in existing if r.get("type") == "A"}
    missing = []
    if apex.lower() not in present:
        missing.append(apex)
    if www.lower() not in present:
        missing.append(www)
    return missing


def build_redirect_rules(apex: str, www: str, redirect_to: str) -> list[dict]:
    """PURE. See the module docstring's "ASSUMED" section — this body was
    never proven against the live API. One rule per host; `http.host eq`
    never distinguishes scheme, so each rule already redirects both
    http:// and https:// once the record is proxied."""
    def _rule(host: str) -> dict:
        return {
            "ref": f"fleet-order-redirect-{host}",
            "description": f"fleet_order: redirect {host} to {redirect_to}",
            "expression": f'http.host eq "{host}"',
            "action": "redirect",
            "action_parameters": {
                "from_value": {
                    "target_url": {"value": redirect_to},
                    "status_code": 301,
                    "preserve_query_string": True,
                }
            },
        }
    return [_rule(apex), _rule(www)]


def missing_redirect_rules(existing_rules: list[dict], apex: str, www: str) -> list[str]:
    """PURE: which of `[apex, www]` have no rule with this module's own
    `ref` naming convention in the ruleset's current `rules` list yet."""
    refs = {r.get("ref") for r in existing_rules}
    missing = []
    if f"fleet-order-redirect-{apex}" not in refs:
        missing.append(apex)
    if f"fleet-order-redirect-{www}" not in refs:
        missing.append(www)
    return missing


# ══════════════════════════════════════════════════════════════ token policy merge (pure)

_ZONE_RESOURCE_PREFIX = "com.cloudflare.api.account.zone."


def _token_zone_ids(token: dict) -> set[str]:
    """PURE: every zone id named in any of the token's policies' `resources`
    maps (keys shaped `com.cloudflare.api.account.zone.<zone_id>`)."""
    ids: set[str] = set()
    for policy in token.get("policies") or []:
        for key in (policy.get("resources") or {}):
            if key.startswith(_ZONE_RESOURCE_PREFIX):
                ids.add(key[len(_ZONE_RESOURCE_PREFIX):])
    return ids


def merge_token_zone_resources(policies: list[dict], new_zone_ids) -> list[dict]:
    """PURE: a NEW policies list (never mutates the input) with
    `new_zone_ids` added to the first policy's `resources` map, reusing
    whichever value ('*' on every scoped token this package has seen) an
    existing zone-scoped resource key already carries. `PUT
    /accounts/{id}/tokens/{id}` REPLACES the whole policy list per
    Cloudflare's own docs, so the caller must resend every existing policy
    — this returns the full list back, not a diff."""
    policies = [dict(p, resources=dict(p.get("resources") or {})) for p in policies]
    if not policies:
        return [_dns_policy_for_zones(new_zone_ids)]
    sample_value = "*"
    for p in policies:
        for v in (p.get("resources") or {}).values():
            sample_value = v
            break
        if p.get("resources"):
            break
    target = policies[0]
    for zone_id in sorted(new_zone_ids):
        target["resources"][f"{_ZONE_RESOURCE_PREFIX}{zone_id}"] = sample_value
    return policies


def _dns_policy_for_zones(zone_ids) -> dict:
    """PURE. UNCERTAIN — see the module docstring: the permission-group ids
    below are placeholders. A real mint needs `GET
    /accounts/{id}/tokens/permission_groups` first to resolve "DNS Write"
    and "Zone Read" to this account's actual ids."""
    return {
        "effect": "allow",
        "permission_groups": [
            {"id": "<resolve: DNS Write>"},
            {"id": "<resolve: Zone Read>"},
        ],
        "resources": {f"{_ZONE_RESOURCE_PREFIX}{z}": "*" for z in sorted(zone_ids)},
    }


def _chunks(seq: list, n: int):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def _domain_rid(name: str) -> str:
    return (name or "").strip().lower()


# ══════════════════════════════════════════════════════════════ vendor clients

class CloudflareError(RuntimeError):
    """A Cloudflare API call failed, raised, or came back `success: false`.
    Vendor text kept VERBATIM, never paraphrased — mirrors `InboxKitError`
    (`inboxkit_export.py`)."""


class CloudflareClient:
    """Thin urllib REST client — one overridable `_request` seam, no
    external dependency, matching `InboxKitClient`'s own posture."""

    def __init__(self, api_token: str, account_id: str, base_url: str = CF_BASE):
        self.api_token = api_token
        self.account_id = account_id
        self.base_url = base_url

    def _request(self, method: str, path: str, *, params: dict | None = None,
                 body: dict | None = None) -> dict:
        query = ("?" + urllib.parse.urlencode(params)) if params else ""
        url = self.base_url + path + query
        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        req = urllib.request.Request(url, method=method, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                parsed = json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            raise CloudflareError(
                f"cloudflare {method} {path} -> {e.code}: "
                f"{e.read()[:500].decode(errors='replace')}"
            ) from None
        except urllib.error.URLError as e:
            raise CloudflareError(f"cloudflare {method} {path} -> {e}") from None
        if isinstance(parsed, dict) and parsed.get("success") is False:
            raise CloudflareError(f"cloudflare {method} {path} -> {parsed.get('errors')}")
        return parsed

    def domain_check(self, domains: list[str]) -> dict:
        return self._request("POST", f"/accounts/{self.account_id}/registrar/domain-check",
                              body={"domains": domains})

    def register_domain(self, domain_name: str, *, auto_renew: bool = True,
                         privacy_mode: str = "redaction") -> dict:
        return self._request("POST", f"/accounts/{self.account_id}/registrar/registrations",
                              body={"domain_name": domain_name, "auto_renew": auto_renew,
                                    "privacy_mode": privacy_mode})

    def get_zone(self, domain_name: str) -> dict | None:
        resp = self._request("GET", "/zones", params={"name": domain_name})
        results = resp.get("result") or []
        return results[0] if results else None

    def list_dns_records(self, zone_id: str, *, type_: str | None = None,
                          name: str | None = None) -> list[dict]:
        params = {}
        if type_:
            params["type"] = type_
        if name:
            params["name"] = name
        resp = self._request("GET", f"/zones/{zone_id}/dns_records", params=params)
        return resp.get("result") or []

    def create_dns_record(self, zone_id: str, *, type_: str, name: str, content: str,
                           proxied: bool = True, ttl: int = 1) -> dict:
        body = {"type": type_, "name": name, "content": content, "ttl": ttl}
        if type_ in ("A", "AAAA", "CNAME"):
            body["proxied"] = proxied
        return self._request("POST", f"/zones/{zone_id}/dns_records", body=body)

    def update_dns_record(self, zone_id: str, record_id: str, *, type_: str, name: str,
                           content: str, ttl: int | None = None) -> dict:
        body = {"type": type_, "name": name, "content": content}
        if ttl is not None:
            body["ttl"] = ttl
        return self._request("PUT", f"/zones/{zone_id}/dns_records/{record_id}", body=body)

    def get_redirect_ruleset(self, zone_id: str) -> dict | None:
        try:
            resp = self._request("GET", f"/zones/{zone_id}/rulesets/phases/{REDIRECT_PHASE}/entrypoint")
        except CloudflareError as e:
            if "-> 404" in str(e):
                return None
            raise
        return resp.get("result")

    def create_redirect_ruleset(self, zone_id: str, rules: list[dict], *,
                                 name: str = "fleet_order redirects") -> dict:
        return self._request("POST", f"/zones/{zone_id}/rulesets",
                              body={"name": name, "kind": "zone", "phase": REDIRECT_PHASE,
                                    "rules": rules})

    def put_redirect_ruleset(self, zone_id: str, rules: list[dict], *,
                              name: str = "fleet_order redirects") -> dict:
        return self._request("PUT", f"/zones/{zone_id}/rulesets/phases/{REDIRECT_PHASE}/entrypoint",
                              body={"name": name, "kind": "zone", "phase": REDIRECT_PHASE,
                                    "rules": rules})

    def list_tokens(self) -> list[dict]:
        resp = self._request("GET", f"/accounts/{self.account_id}/tokens")
        return resp.get("result") or []

    def update_token(self, token_id: str, *, name: str, policies: list[dict]) -> dict:
        return self._request("PUT", f"/accounts/{self.account_id}/tokens/{token_id}",
                              body={"name": name, "policies": policies})

    def create_token(self, *, name: str, policies: list[dict]) -> dict:
        return self._request("POST", f"/accounts/{self.account_id}/tokens",
                              body={"name": name, "policies": policies})


class OrderInboxKitClient(_BaseInboxKitClient):
    """Extends `inboxkit_export.InboxKitClient` (same `_request` seam, same
    `Authorization`/`X-Workspace-Id` headers) with the calls THIS module
    needs: connecting a Cloudflare domain, buying mailboxes, and reading the
    wallet balance. Endpoints confirmed against docs.inboxkit.com — see the
    module docstring's certainty table."""

    def connect_cloudflare_domains(self, *, api_token: str, domains: list[str]) -> dict:
        return self._request("POST", "/v1/api/cloudflare-domains/connect",
                              body={"auth_type": "api_token", "api_token": api_token,
                                    "domains": domains})

    def list_cloudflare_domains(self, *, page: int = 1, limit: int = 100) -> dict:
        return self._request("GET", "/v1/api/cloudflare-domains/list",
                              params={"page": page, "limit": limit})

    def buy_mailboxes(self, *, mailboxes: list[dict], use_wallet_balance: bool = True) -> dict:
        return self._request("POST", "/v1/api/mailboxes/buy",
                              body={"mailboxes": mailboxes, "use_wallet_balance": use_wallet_balance})

    def get_wallet(self) -> dict:
        return self._request("GET", "/v1/api/billing/wallet")

    def list_mailboxes_for_domain(self, domain: str, *, page: int = 1, limit: int = 50) -> dict:
        body = {"page": page, "limit": limit, "keyword": "", "domain": domain,
                "domain_uid": "", "uids": []}
        return self._request("POST", "/v1/api/mailboxes/list", body=body)


# ══════════════════════════════════════════════════════════════ stages

def stage_check(cf_client, led, names: list[str], rows: dict) -> list[str]:
    stage = led.stage("check")
    survivors: list[str] = []
    for chunk in _chunks(names, 20):
        try:
            resp = cf_client.domain_check(chunk)
        except CloudflareError as e:
            for name in chunk:
                stage.arrive(name)
                stage.stop(name, "order:not_registrable", detail=str(e))
                rows[name]["registrable"] = f"error: {e}"
            continue
        results = {(d.get("name") or "").lower(): d
                   for d in (resp.get("result", {}).get("domains") or [])}
        for name in chunk:
            stage.arrive(name)
            info = results.get(name)
            if not info:
                stage.stop(name, "order:not_registrable", detail="not present in domain-check response")
                rows[name]["registrable"] = "unknown"
                continue
            if info.get("registrable"):
                stage.pass_on(name)
                rows[name]["registrable"] = True
                survivors.append(name)
            else:
                reason = info.get("reason") or "unavailable"
                stage.stop(name, "order:not_registrable", detail=reason)
                rows[name]["registrable"] = f"false ({reason})"
    return survivors


def stage_register(cf_client, led, names: list[str], rows: dict, *, apply_: bool) -> list[str]:
    stage = led.stage("register")
    survivors: list[str] = []
    for name in names:
        stage.arrive(name)
        try:
            zone = cf_client.get_zone(name)
        except CloudflareError as e:
            stage.stop(name, "order:register_failed", detail=f"zone lookup failed: {e}")
            rows[name]["registered"] = f"error: {e}"
            continue
        if zone:
            stage.flag(name, "order:already_registered", detail=f"zone {zone.get('id')} already exists")
            stage.pass_on(name)
            rows[name]["registered"] = "already"
            rows[name]["_zone_id"] = zone.get("id")
            survivors.append(name)
            continue
        if not apply_:
            stage.flag(name, "order:dry_run",
                       detail=f"would register for ${REGISTER_COST_USD:.2f}, "
                              f"auto_renew on, WHOIS redaction on")
            stage.pass_on(name)
            rows[name]["registered"] = "would register"
            survivors.append(name)
            continue
        try:
            resp = cf_client.register_domain(name)
        except CloudflareError as e:
            stage.stop(name, "order:register_failed", detail=str(e))
            rows[name]["registered"] = f"failed: {e}"
            continue
        result = resp.get("result") or {}
        state = result.get("state")
        if state == "succeeded":
            stage.pass_on(name)
            rows[name]["registered"] = "registered"
            survivors.append(name)
        else:
            err = (result.get("error") or {}).get("message") or state
            stage.stop(name, "order:register_failed", detail=str(err))
            rows[name]["registered"] = f"failed: {err}"
    return survivors


def stage_zone(cf_client, led, names: list[str], rows: dict, *, redirect_to: str,
               apply_: bool, sleep=time.sleep, max_wait_attempts: int = 6,
               poll_interval: float = 5.0) -> list[str]:
    stage = led.stage("zone")
    survivors: list[str] = []
    for name in names:
        stage.arrive(name)
        try:
            zone = cf_client.get_zone(name)
        except CloudflareError as e:
            stage.stop(name, "order:zone_not_active", detail=f"zone lookup failed: {e}")
            rows[name]["zone"] = f"error: {e}"
            continue
        attempts = 0
        while zone and zone.get("status") != "active" and apply_ and attempts < max_wait_attempts:
            sleep(poll_interval)
            zone = cf_client.get_zone(name)
            attempts += 1
        if not zone:
            stage.stop(name, "order:zone_not_active", detail="no zone found for this domain yet")
            rows[name]["zone"] = "missing"
            continue
        if zone.get("status") != "active":
            stage.stop(name, "order:zone_not_active", detail=f"status={zone.get('status')!r}")
            rows[name]["zone"] = f"not active ({zone.get('status')})"
            continue
        zone_id = zone.get("id")
        rows[name]["_zone_id"] = zone_id
        rows[name]["zone"] = "active"

        apex, www = apex_and_www(name)
        try:
            existing_a = cf_client.list_dns_records(zone_id, type_="A")
            ruleset = cf_client.get_redirect_ruleset(zone_id)
        except CloudflareError as e:
            stage.stop(name, "order:zone_not_active", detail=f"dns/ruleset read failed: {e}")
            rows[name]["redirect"] = f"error: {e}"
            continue
        missing_a = missing_a_records(existing_a, apex, www)
        existing_rules = (ruleset or {}).get("rules") or []
        missing_rules = missing_redirect_rules(existing_rules, apex, www)

        if not missing_a and not missing_rules:
            stage.flag(name, "order:zone_already_ready",
                       detail="apex/www A records and redirect rules already present")
            stage.pass_on(name)
            rows[name]["redirect"] = "already"
            survivors.append(name)
            continue

        if not apply_:
            stage.flag(name, "order:dry_run",
                       detail=f"would create A record(s) {missing_a}, redirect rule(s) {missing_rules}")
            stage.pass_on(name)
            rows[name]["redirect"] = "would create"
            survivors.append(name)
            continue

        try:
            for host in missing_a:
                cf_client.create_dns_record(zone_id, type_="A", name=host,
                                             content=PLACEHOLDER_IP, proxied=True)
            if missing_rules:
                all_rules = build_redirect_rules(apex, www, redirect_to)
                to_add = [r for host in missing_rules for r in all_rules
                          if r["ref"] == f"fleet-order-redirect-{host}"]
                if ruleset is None:
                    cf_client.create_redirect_ruleset(zone_id, existing_rules + to_add)
                else:
                    cf_client.put_redirect_ruleset(zone_id, existing_rules + to_add)
        except CloudflareError as e:
            stage.stop(name, "order:zone_not_active", detail=f"dns/ruleset write failed: {e}")
            rows[name]["redirect"] = f"failed: {e}"
            continue
        stage.pass_on(name)
        rows[name]["redirect"] = "created"
        survivors.append(name)
    return survivors


def stage_token(cf_client, led, names: list[str], rows: dict, *, apply_: bool,
                 token_name_substr: str = "inboxkit") -> list[str]:
    stage = led.stage("token")
    survivors: list[str] = []
    if not names:
        return survivors
    for name in names:
        stage.arrive(name)

    zone_ids: dict[str, str | None] = {}
    for name in names:
        zid = rows[name].get("_zone_id")
        if not zid:
            try:
                z = cf_client.get_zone(name)
            except CloudflareError:
                z = None
            zid = z.get("id") if z else None
            if zid:
                rows[name]["_zone_id"] = zid
        zone_ids[name] = zid

    try:
        tokens = cf_client.list_tokens()
    except CloudflareError as e:
        for name in names:
            stage.stop(name, "order:token_extend_failed", detail=f"could not list tokens: {e}")
            rows[name]["token"] = f"error: {e}"
        return survivors

    match = next((t for t in tokens if token_name_substr in (t.get("name") or "").lower()), None)
    needed_zone_ids = {z for z in zone_ids.values() if z}

    if match is None:
        if not apply_:
            for name in names:
                stage.flag(name, "order:dry_run", detail="no inboxkit-named token found; would mint a new one")
                stage.pass_on(name)
                rows[name]["token"] = "would mint new"
                survivors.append(name)
            return survivors
        try:
            new_token = cf_client.create_token(
                name=f"inboxkit-dns-{now_iso()[:10]}",
                policies=[_dns_policy_for_zones(needed_zone_ids)],
            )
        except CloudflareError as e:
            for name in names:
                stage.stop(name, "order:token_extend_failed", detail=f"mint failed: {e}")
                rows[name]["token"] = f"failed: {e}"
            return survivors
        value = (new_token.get("result") or {}).get("value")
        if value:
            print("NEW Cloudflare token minted for InboxKit DNS access — store this as "
                  "CLOUDFLARE_INBOXKIT_TOKEN in .env by hand (shown once, never written "
                  f"to any report): {value}")
        for name in names:
            stage.flag(name, "order:token_minted_new", detail="no inboxkit-named token existed")
            stage.pass_on(name)
            rows[name]["token"] = "new token minted"
            survivors.append(name)
        return survivors

    existing_zone_ids = _token_zone_ids(match)
    missing = needed_zone_ids - existing_zone_ids
    if not missing:
        for name in names:
            stage.flag(name, "order:token_already_covers", detail="")
            stage.pass_on(name)
            rows[name]["token"] = "already covers"
            survivors.append(name)
        return survivors

    if not apply_:
        for name in names:
            stage.flag(name, "order:dry_run",
                       detail=f"would extend {match.get('name')!r} to {len(missing)} new zone(s)")
            stage.pass_on(name)
            rows[name]["token"] = "would extend"
            survivors.append(name)
        return survivors

    new_policies = merge_token_zone_resources(match.get("policies") or [], missing)
    try:
        cf_client.update_token(match["id"], name=match.get("name"), policies=new_policies)
    except CloudflareError as e:
        for name in names:
            stage.stop(name, "order:token_extend_failed", detail=str(e))
            rows[name]["token"] = f"failed: {e}"
        return survivors
    for name in names:
        stage.pass_on(name)
        rows[name]["token"] = "extended"
        survivors.append(name)
    return survivors


def stage_connect(cf_client, ik_client, led, names: list[str], rows: dict, *, apply_: bool) -> list[str]:
    stage = led.stage("connect")
    survivors: list[str] = []
    if not names:
        return survivors
    try:
        listing = ik_client.list_cloudflare_domains()
    except InboxKitError as e:
        for name in names:
            stage.arrive(name)
            stage.stop(name, "order:connect_failed", detail=f"could not list connected domains: {e}")
            rows[name]["connected"] = f"error: {e}"
        return survivors
    connected = {(d.get("name") or "").lower() for d in (listing.get("domains") or [])}

    pending: list[str] = []
    for name in names:
        stage.arrive(name)
        if name in connected:
            stage.flag(name, "order:already_connected", detail="")
            stage.pass_on(name)
            rows[name]["connected"] = "already"
            survivors.append(name)
        else:
            pending.append(name)

    if not pending:
        return survivors

    if not apply_:
        for name in pending:
            stage.flag(name, "order:dry_run", detail="would connect in user_cloudflare mode")
            stage.pass_on(name)
            rows[name]["connected"] = "would connect"
            survivors.append(name)
        return survivors

    scoped_token = os.environ.get("CLOUDFLARE_INBOXKIT_TOKEN", "")
    try:
        resp = ik_client.connect_cloudflare_domains(api_token=scoped_token, domains=pending)
    except InboxKitError as e:
        for name in pending:
            stage.stop(name, "order:connect_failed", detail=str(e))
            rows[name]["connected"] = f"failed: {e}"
        return survivors
    ok_names = {(d.get("name") or "").lower() for d in (resp.get("domains") or [])}
    result_by_name = {(r.get("zone_name") or "").lower(): r for r in (resp.get("results") or [])}
    for name in pending:
        if name in ok_names:
            stage.pass_on(name)
            rows[name]["connected"] = "connected"
            survivors.append(name)
        else:
            detail = "not present in connect response"
            r = result_by_name.get(name)
            if r is not None and not r.get("success", True):
                detail = str(r.get("message") or r)
            stage.stop(name, "order:connect_failed", detail=detail)
            rows[name]["connected"] = f"failed: {detail}"
    return survivors


def stage_buy(ik_client, led, names: list[str], rows: dict, domains_cfg: dict, *,
              apply_: bool) -> list[str]:
    stage = led.stage("buy")
    survivors: list[str] = []
    if not names:
        return survivors

    pending: list[tuple[str, list[dict]]] = []
    for name in names:
        stage.arrive(name)
        cfg = domains_cfg[name]
        wanted = cfg.get("mailboxes") or []
        try:
            existing = ik_client.list_mailboxes_for_domain(name)
        except InboxKitError as e:
            stage.stop(name, "order:buy_failed", detail=f"could not read existing mailboxes: {e}")
            rows[name]["bought"] = f"error: {e}"
            continue
        existing_usernames = {(mb.get("username") or "").lower()
                               for mb in (existing.get("mailboxes") or [])}
        still_needed = [mb for mb in wanted
                        if (mb.get("username") or "").lower() not in existing_usernames]
        if not still_needed:
            stage.flag(name, "order:already_bought", detail="every planned mailbox already exists")
            stage.pass_on(name)
            rows[name]["bought"] = "already"
            survivors.append(name)
            continue
        pending.append((name, still_needed))

    if not pending:
        return survivors

    total_needed = sum(len(mbs) for _, mbs in pending)
    try:
        wallet = ik_client.get_wallet()
    except InboxKitError as e:
        for name, _ in pending:
            stage.stop(name, "order:buy_failed", detail=f"could not read wallet balance: {e}")
            rows[name]["bought"] = f"error: {e}"
        return survivors
    credits_remaining = wallet.get("credits_remaining")

    if credits_remaining is not None and credits_remaining < CREDITS_PER_MAILBOX * total_needed:
        needed = CREDITS_PER_MAILBOX * total_needed
        for name, _ in pending:
            stage.stop(name, "order:insufficient_credits",
                       detail=f"{credits_remaining} credits remaining, need {needed} "
                              f"for {total_needed} mailbox(es) across this batch")
            rows[name]["bought"] = "insufficient credits"
        return survivors

    if not apply_:
        for name, mbs in pending:
            stage.flag(name, "order:dry_run", detail=f"would buy {len(mbs)} mailbox(es)")
            stage.pass_on(name)
            rows[name]["bought"] = f"would buy {len(mbs)}"
            survivors.append(name)
        return survivors

    for name, mbs in pending:
        cfg = domains_cfg[name]
        platform = (cfg.get("platform") or "").upper()
        body_mailboxes = [
            {"first_name": mb.get("first_name", ""), "last_name": mb.get("last_name", ""),
             "domain_name": name, "username": mb.get("username", ""), "platform": platform}
            for mb in mbs
        ]
        try:
            resp = ik_client.buy_mailboxes(mailboxes=body_mailboxes, use_wallet_balance=True)
        except InboxKitError as e:
            stage.stop(name, "order:buy_failed", detail=str(e))
            rows[name]["bought"] = f"failed: {e}"
            continue
        if resp.get("error"):
            stage.stop(name, "order:buy_failed", detail=str(resp.get("message") or "error: true"))
            rows[name]["bought"] = f"failed: {resp.get('message')}"
            continue
        stage.pass_on(name)
        rows[name]["bought"] = f"bought {len(mbs)}"
        survivors.append(name)
    return survivors


def stage_await(ik_client, led, names: list[str], rows: dict, domains_cfg: dict, *,
                 apply_: bool, wait_minutes: int = 0, sleep=time.sleep) -> list[str]:
    stage = led.stage("await")
    survivors: list[str] = []
    if not names:
        return survivors

    if not apply_:
        for name in names:
            stage.arrive(name)
            stage.flag(name, "order:dry_run", detail="would poll mailboxes/list for active status")
            stage.pass_on(name)
            rows[name]["active"] = "would check"
            survivors.append(name)
        return survivors

    max_attempts = max(1, int(wait_minutes * 60 // POLL_INTERVAL_SECONDS) + 1) if wait_minutes > 0 else 1
    for name in names:
        stage.arrive(name)
        wanted = {(mb.get("username") or "").lower()
                  for mb in (domains_cfg[name].get("mailboxes") or [])}
        attempt = 0
        still_pending: set[str] | None = wanted
        errored: str | None = None
        while True:
            try:
                resp = ik_client.list_mailboxes_for_domain(name)
            except InboxKitError as e:
                errored = str(e)
                break
            by_username = {(mb.get("username") or "").lower(): mb.get("status")
                           for mb in (resp.get("mailboxes") or [])}
            still_pending = {u for u in wanted if by_username.get(u) != "active"}
            attempt += 1
            if not still_pending or attempt >= max_attempts:
                break
            sleep(POLL_INTERVAL_SECONDS)
        if errored is not None:
            stage.stop(name, "order:not_active_yet", detail=f"could not read mailbox status: {errored}")
            rows[name]["active"] = f"error: {errored}"
            continue
        if still_pending:
            stage.stop(name, "order:not_active_yet",
                       detail=f"{len(still_pending)} of {len(wanted)} still provisioning: "
                              f"{sorted(still_pending)}")
            rows[name]["active"] = f"{len(wanted) - len(still_pending)}/{len(wanted)}"
            continue
        stage.pass_on(name)
        rows[name]["active"] = "all active"
        survivors.append(name)
    return survivors


def stage_dmarc(cf_client, led, names: list[str], rows: dict, *, apply_: bool) -> list[str]:
    stage = led.stage("dmarc")
    survivors: list[str] = []
    for name in names:
        stage.arrive(name)
        zone_id = rows[name].get("_zone_id")
        if not zone_id:
            try:
                zone = cf_client.get_zone(name)
            except CloudflareError as e:
                stage.stop(name, "order:dmarc_missing", detail=f"zone lookup failed: {e}")
                rows[name]["dmarc"] = f"error: {e}"
                continue
            zone_id = zone.get("id") if zone else None
        if not zone_id:
            stage.stop(name, "order:dmarc_missing", detail="no zone found for this domain")
            rows[name]["dmarc"] = "no zone"
            continue
        try:
            records = cf_client.list_dns_records(zone_id, type_="TXT", name=f"_dmarc.{name}")
        except CloudflareError as e:
            stage.stop(name, "order:dmarc_missing", detail=f"read failed: {e}")
            rows[name]["dmarc"] = f"error: {e}"
            continue
        if not records:
            stage.stop(name, "order:dmarc_missing", detail="InboxKit has not written a DMARC record yet")
            rows[name]["dmarc"] = "missing"
            continue
        record = records[0]
        current = record.get("content", "")
        policy = dmarc_policy(current)
        if policy == "none":
            stage.flag(name, "order:already_p_none", detail="")
            stage.pass_on(name)
            rows[name]["dmarc"] = "already p=none"
            survivors.append(name)
            continue
        new_content = rewrite_dmarc_policy(current, "none")
        if not apply_:
            stage.flag(name, "order:dry_run", detail=f"would rewrite {current!r} -> {new_content!r}")
            stage.pass_on(name)
            rows[name]["dmarc"] = f"would set p=none (was {policy})"
            survivors.append(name)
            continue
        try:
            cf_client.update_dns_record(zone_id, record["id"], type_="TXT",
                                         name=record.get("name", f"_dmarc.{name}"),
                                         content=new_content)
        except CloudflareError as e:
            stage.stop(name, "order:dmarc_missing", detail=f"write failed: {e}")
            rows[name]["dmarc"] = f"failed: {e}"
            continue
        stage.pass_on(name)
        rows[name]["dmarc"] = "set p=none"
        survivors.append(name)
    return survivors


# ══════════════════════════════════════════════════════════════ orchestration

def print_table(rows: dict) -> None:
    header = "  ".join(COLUMNS)
    print(header)
    for name in sorted(rows):
        row = rows[name]
        print("  ".join(str(row.get(col)) for col in COLUMNS))


def run_order(plan: dict, *, apply_: bool, cf_client, ik_client,
              only: str | None = None, from_stage: str | None = None,
              wait_minutes: int = 0, label: str | None = None,
              directory: str | None = None, sleep=time.sleep) -> tuple[int, dict]:
    """The whole order pipeline, minus argument parsing. `only` runs exactly
    ONE named stage; `from_stage` runs that stage through the end of
    `ORDER_STAGES`; neither runs the whole pipeline from `check`. Every
    domain in `plan['domains']` is the input to whichever stage runs
    FIRST this invocation — later stages only see whoever the prior stage
    (this run) passed."""
    started = now_iso()
    problems = validate_plan(plan)
    if problems:
        for p in problems:
            print(f"plan invalid: {p}", file=sys.stderr)
        return 2, {}

    label = label or plan.get("batch") or "fleet-order"
    led = Ledger("fleet_order", vocabulary=ORDER_REASONS, flag_vocabulary=ORDER_FLAGS)

    domains_cfg: dict[str, dict] = {}
    rows: dict[str, dict] = {}
    for d in plan["domains"]:
        name = _domain_rid(d.get("name"))
        domains_cfg[name] = d
        rows[name] = {col: None for col in COLUMNS}
        rows[name]["domain"] = name
        rows[name]["platform"] = d.get("platform")

    if only is not None:
        if only not in ORDER_STAGES:
            print(f"unknown stage {only!r}", file=sys.stderr)
            return 2, {}
        stage_order = [only]
    elif from_stage is not None:
        if from_stage not in ORDER_STAGES:
            print(f"unknown stage {from_stage!r}", file=sys.stderr)
            return 2, {}
        stage_order = list(ORDER_STAGES[ORDER_STAGES.index(from_stage):])
    else:
        stage_order = list(ORDER_STAGES)

    redirect_to = plan.get("redirect_to")
    funcs = {
        "check": lambda names: stage_check(cf_client, led, names, rows),
        "register": lambda names: stage_register(cf_client, led, names, rows, apply_=apply_),
        "zone": lambda names: stage_zone(cf_client, led, names, rows, redirect_to=redirect_to,
                                          apply_=apply_, sleep=sleep),
        "token": lambda names: stage_token(cf_client, led, names, rows, apply_=apply_),
        "connect": lambda names: stage_connect(cf_client, ik_client, led, names, rows, apply_=apply_),
        "buy": lambda names: stage_buy(ik_client, led, names, rows, domains_cfg, apply_=apply_),
        "await": lambda names: stage_await(ik_client, led, names, rows, domains_cfg, apply_=apply_,
                                            wait_minutes=wait_minutes, sleep=sleep),
        "dmarc": lambda names: stage_dmarc(cf_client, led, names, rows, apply_=apply_),
    }

    surviving = sorted(domains_cfg)
    for stage_name in stage_order:
        surviving = funcs[stage_name](surviving)

    ended = now_iso()
    print_table(rows)
    report_rows = {name: {k: v for k, v in row.items() if not k.startswith("_")}
                   for name, row in rows.items()}
    _, report = write_report(
        tool=TOOL, label=label, ledger=led, started=started, ended=ended,
        applied=apply_, extra={"batch": plan.get("batch"), "stages_run": stage_order,
                               "rows": report_rows},
        directory=directory,
    )
    if not report.get("balanced", True):
        print(led.render(), file=sys.stderr)
        return 1, report
    return 0, report


# ══════════════════════════════════════════════════════════════ CLI

def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)

    if argv and argv[0] == "--selftest":
        from . import test_fleet_order
        return test_fleet_order.main()

    parser = argparse.ArgumentParser(prog="python3 -m tools.ingest.fleet_order")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="run the pipeline (default: every stage, dry run)")
    p_run.add_argument("--plan", required=True)
    p_run.add_argument("--apply", action="store_true")
    p_run.add_argument("--label", default=None)
    p_run.add_argument("--workspace", default=DEFAULT_WORKSPACE)
    p_run.add_argument("--wait-minutes", type=int, default=0)
    p_run.add_argument("--only", choices=ORDER_STAGES, default=None)
    p_run.add_argument("--from", dest="from_stage", choices=ORDER_STAGES, default=None)

    # Every stage is ALSO its own subcommand — sugar for `run --only <stage>`,
    # and the shape the task's own acceptance command uses
    # (`fleet_order check --plan ...`).
    for stage in ORDER_STAGES:
        p_stage = sub.add_parser(stage)
        p_stage.add_argument("--plan", required=True)
        p_stage.add_argument("--apply", action="store_true")
        p_stage.add_argument("--label", default=None)
        p_stage.add_argument("--workspace", default=DEFAULT_WORKSPACE)
        p_stage.add_argument("--wait-minutes", type=int, default=0)

    args = parser.parse_args(argv)

    with open(args.plan) as f:
        plan = json.load(f)

    if args.command == "run":
        only, from_stage = args.only, args.from_stage
    else:
        only, from_stage = args.command, None

    stage_set = {only} if only else set(ORDER_STAGES[ORDER_STAGES.index(from_stage):]) \
        if from_stage else set(ORDER_STAGES)

    env = load_env()
    missing = []
    if not env["cloudflare_account_id"]:
        missing.append("CLOUDFLARE_ACCOUNT_ID")
    if not env["cloudflare_api_token"]:
        missing.append("CLOUDFLARE_API_TOKEN")
    if stage_set & {"connect", "buy", "await"} and not env["inboxkit_api_key"]:
        missing.append("INBOXKIT_API_KEY")
    if "connect" in stage_set and args.apply and not env["cloudflare_inboxkit_token"]:
        missing.append("CLOUDFLARE_INBOXKIT_TOKEN")
    if missing:
        print(f"missing required env var(s): {', '.join(missing)} "
              f"(set -a && . ./.env && set +a)", file=sys.stderr)
        return 2

    cf_client = CloudflareClient(env["cloudflare_api_token"], env["cloudflare_account_id"])
    ik_client = OrderInboxKitClient(env["inboxkit_api_key"], args.workspace)

    code, _ = run_order(plan, apply_=args.apply, cf_client=cf_client, ik_client=ik_client,
                        only=only, from_stage=from_stage, wait_minutes=args.wait_minutes,
                        label=args.label)
    return code


if __name__ == "__main__":
    sys.exit(main())
