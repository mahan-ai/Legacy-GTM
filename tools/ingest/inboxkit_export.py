"""
tools/ingest/inboxkit_export.py — exports `fleet.py`'s own
`fleet_credentials.csv` shape from InboxKit's mailbox API, so a pilot fleet
provisioned in InboxKit reaches `fleet connect` without a hand-typed CSV.

Two REST calls (verified against docs.inboxkit.com 2026-09-17 — see the
notes below for where the task's own assumptions and the live docs
diverged): `POST /v1/api/mailboxes/list` (paginated; a mailbox carries
`uid`, `username`+`domain_name` — never a bare `email` field — `first_name`,
`last_name`, `platform` (the docs' own response-schema page names only
`GOOGLE`/`MICROSOFT` — but a live 400 on the list call itself
(2026-09-17, `"platform must be one of [GOOGLE, MICROSOFT, AZURE, SMTP]"`)
proves the real enum is bigger; `AZURE` and `SMTP` are both real, live
values and are still `export:platform_unsupported` here for lack of a
documented SMTP/IMAP host pair to send), and `status` (a MUCH bigger enum than the task named — the
task's `scheduled|processing|configuring_auth|active|failed|suspended`
subset is real, just not exhaustive: `list-mailboxes` documents 20 values.
`'active'` is the only one this module ever passes)); `GET
/v1/api/mailboxes/show-credentials?uid=<uid>` (plaintext `password`,
`secret`, `app_password` — no platform field on the response itself, so the
caller decides which key it wants).

Two ledger stages, matching the ledger law (`tools/CLAUDE.md`):

    mailboxes    arrived = every mailbox InboxKit listed
                 passed  = status 'active' AND platform in PLATFORM_HOSTS
                 stopped = export:not_active | export:platform_unsupported

    credentials  arrived = every mailbox `mailboxes` passed
                 passed  = a usable password/app_password came back
                 stopped = export:no_credentials | export:api_error

A CREDENTIAL never reaches a print, a report, or an exception message —
only the run report's own counts and per-row (uid, reason) pairs, exactly
`fleet.safe_row`'s posture, reused here rather than re-invented. The CSV is
the ONLY place a secret is written, and only under `--write`; the default
is a dry run that reports what it would export and writes nothing.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Iterator

from .fleet import CREDENTIAL_COLUMNS, _gitignore_guard, _resolve
from .ledger import Ledger
from .reasons import INBOXKIT_FLAGS, INBOXKIT_REASONS
from .report import now_iso, write_report

TOOL = "ingest"
BASE_URL = "https://api.inboxkit.com"
DEFAULT_OUT = "tools/ingest/fleet_credentials.csv"
# Same literal `smartlead.py`/`heyreach.py` already send — the bare
# `Python-urllib/3.x` default UA trips Cloudflare's bot-signature check
# (live-confirmed 2026-09-17: a 403 "Error 1010: Access denied" from
# `POST /v1/api/mailboxes/list` with no other header changed).
USER_AGENT = "gtm-hub-dispatch/1.0"

# The two platforms with a documented (and live-confirmed) SMTP/IMAP host
# pair. `AZURE` and `SMTP` are real live platform values too (see the
# `list_mailboxes` docstring note) but have no known host pair to send, so a
# mailbox on either stops `export:platform_unsupported` rather than guess.
# Host/port facts per the task's own brief, unchanged.
PLATFORM_HOSTS = {
    "GOOGLE": {"smtp_host": "smtp.gmail.com", "smtp_port": 587,
               "imap_host": "imap.gmail.com", "imap_port": 993},
    "MICROSOFT": {"smtp_host": "smtp.office365.com", "smtp_port": 587,
                  "imap_host": "outlook.office365.com", "imap_port": 993},
}

# The one status value this module ever treats as exportable. InboxKit's own
# `list-mailboxes` documents 20 status values (active, inactive, scheduled,
# scheduled_for_cancellation, cancelled, pending, processing,
# waiting_for_dns_propagation, failed, deleted, suspended, archived,
# waiting_for_activation_email, activation_email_received,
# configuring_workspace, configuring_dns, configuring_dkim,
# configuring_auth, finalizing_setup, renewal_failed) — every one of the
# other 19 stops `export:not_active`, not just the handful the task named.
ACTIVE_STATUS = "active"


class InboxKitError(RuntimeError):
    """A `_request` call failed — vendor text kept verbatim, never a
    credential (no credential ever reaches an exception message)."""


class InboxKitClient:
    """Thin REST client. `_request` is the one seam a fake HTTP layer
    replaces for `--selftest` — mirrors `smartlead.py`/`heyreach.py`'s own
    posture of a single overridable method rather than a mock per call."""

    def __init__(self, api_key: str, workspace: str, base_url: str = BASE_URL):
        self.api_key = api_key
        self.workspace = workspace
        self.base_url = base_url

    def _request(self, method: str, path: str, *, params: dict | None = None,
                body: dict | None = None) -> dict:
        query = ("?" + urllib.parse.urlencode(params)) if params else ""
        url = self.base_url + path + query
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "X-Workspace-Id": self.workspace,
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
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            raise InboxKitError(
                f"inboxkit {method} {path} -> {e.code}: "
                f"{e.read()[:300].decode(errors='replace')}"
            ) from None
        except urllib.error.URLError as e:
            raise InboxKitError(f"inboxkit {method} {path} -> {e}") from None

    def list_mailboxes(self, *, status: str | None = None, page: int = 1,
                       limit: int = 100) -> dict:
        # `platform` is a live 400 on an EMPTY string — "platform must be one
        # of [GOOGLE, MICROSOFT, AZURE, SMTP]" (confirmed 2026-09-17) — so it
        # is only sent when a caller actually wants to filter by it; omitted
        # entirely otherwise, exactly like `status` already was. This also
        # confirms the real platform enum is bigger than the docs' own
        # response-schema example (GOOGLE/MICROSOFT only): AZURE and SMTP are
        # both real, live values — this module still treats both as
        # `export:platform_unsupported` since neither has a documented
        # SMTP/IMAP host pair to send.
        body = {"page": page, "limit": limit, "keyword": "", "domain": "",
                "domain_uid": "", "uids": []}
        if status:
            body["status"] = status
        return self._request("POST", "/v1/api/mailboxes/list", body=body)

    def show_credentials(self, uid: str) -> dict:
        return self._request("GET", "/v1/api/mailboxes/show-credentials",
                             params={"uid": uid})


def iter_mailboxes(client, *, status: str | None = None, page_size: int = 100) -> Iterator[dict]:
    """Walks every page `list_mailboxes` returns. Stops on an empty page,
    or once `current_page >= pages` when the response actually carries a
    `pages` count (it can legitimately read 0 on a workspace with none
    yet — the docs' own worked example does exactly that, which is why an
    empty `mailboxes` list is checked FIRST, independent of `pages`).
    Falls back to comparing this page's length against the response's own
    `limit` (never the `page_size` this call happened to ask for — a
    server is free to cap a page smaller) only when `pages` is absent."""
    page = 1
    while True:
        resp = client.list_mailboxes(status=status, page=page, limit=page_size)
        mailboxes = resp.get("mailboxes") or []
        if not mailboxes:
            return
        for mb in mailboxes:
            yield mb
        pages = resp.get("pages")
        current_page = resp.get("current_page") or page
        if pages:
            if current_page >= pages:
                return
        else:
            reported_limit = resp.get("limit") or page_size
            if len(mailboxes) < reported_limit:
                return
        page += 1


def mailbox_email(mb: dict) -> str:
    """PURE: the docs' own `list-mailboxes` response never carries a bare
    `email` field, only `username` + `domain_name` — build it, but still
    honour an `email` key if some future response shape (or a hand-built
    fixture) supplies one directly."""
    email = (mb.get("email") or "").strip()
    if email:
        return email
    username = (mb.get("username") or "").strip()
    domain = (mb.get("domain_name") or "").strip()
    return f"{username}@{domain}" if username and domain else ""


def credential_secret(platform: str, creds: dict) -> str:
    """PURE: which `show-credentials` field this platform's SMTP/IMAP login
    actually uses. Google mailboxes are always an app password (the task's
    own documented fact); Microsoft falls back to `password` when no
    `app_password` came back, matching the task's stated Microsoft rule."""
    app_password = (creds.get("app_password") or "").strip()
    password = (creds.get("password") or "").strip()
    if platform == "GOOGLE":
        return app_password
    return app_password or password


def build_row(mb: dict, secret: str, *, daily_limit: int | None,
             daily_limit_google: int | None = None,
             daily_limit_microsoft: int | None = None) -> dict:
    """PURE: one InboxKit mailbox + its resolved secret -> one
    `fleet.CREDENTIAL_COLUMNS`-shaped row, plus `daily_limit`.
    `smtp_user`/`imap_user` are the same address and
    `smtp_password`/`imap_password` are the same secret ON PURPOSE — this is
    exactly the shape `fleet.imap_mismatch` requires to avoid
    `fleet:imap_user_differs` once this CSV reaches `fleet connect`.

    `daily_limit_google`/`daily_limit_microsoft` (adopted platform-ramp
    plan) override the uniform `daily_limit` for a mailbox on that
    platform, WHEN GIVEN — the row's own `mb['platform']` (already the
    same `GOOGLE`/`MICROSOFT` this function keys `PLATFORM_HOSTS` off of)
    decides which override applies, never a second lookup. Passing
    neither leaves every existing invocation's uniform behaviour byte for
    byte unchanged — this is an opt-in, not a new default."""
    platform = (mb.get("platform") or "").upper()
    hosts = PLATFORM_HOSTS[platform]
    email = mailbox_email(mb)
    effective_limit = daily_limit
    if platform == "GOOGLE" and daily_limit_google is not None:
        effective_limit = daily_limit_google
    elif platform == "MICROSOFT" and daily_limit_microsoft is not None:
        effective_limit = daily_limit_microsoft
    return {
        "email": email,
        "first_name": mb.get("first_name", "") or "",
        "last_name": mb.get("last_name", "") or "",
        "smtp_host": hosts["smtp_host"],
        "smtp_port": hosts["smtp_port"],
        "smtp_user": email,
        "smtp_password": secret,
        "imap_host": hosts["imap_host"],
        "imap_port": hosts["imap_port"],
        "imap_user": email,
        "imap_password": secret,
        "daily_limit": effective_limit if effective_limit is not None else "",
    }


def write_csv(rows: list[dict], path: str) -> None:
    fieldnames = list(CREDENTIAL_COLUMNS) + ["daily_limit"]
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


def run_export(client, *, status_filter: str | None = None,
               daily_limit: int | None = None,
               daily_limit_google: int | None = None,
               daily_limit_microsoft: int | None = None,
               label: str | None = None,
               out_path: str = DEFAULT_OUT, write: bool = False,
               directory: str | None = None) -> tuple[int, dict]:
    """The whole export, minus argument parsing and the gitignore guard on
    the OUTPUT path (mirrors `fleet.main`'s guard on the input CSV — this
    module is the one writing the secrets, so the guard runs here, in
    `main`, before any byte is written, not inside this function)."""
    started = now_iso()
    label = label or "inboxkit-export"
    led = Ledger("inboxkit_export", vocabulary=INBOXKIT_REASONS, flag_vocabulary=INBOXKIT_FLAGS)
    mail_stage = led.stage("mailboxes")
    cred_stage = led.stage("credentials", input="mailboxes")

    survivors: list[dict] = []
    mail_rows: list[dict] = []
    for i, mb in enumerate(iter_mailboxes(client, status=status_filter), start=1):
        uid = (mb.get("uid") or "").strip() or f"row{i}:<no-uid>"
        mail_stage.arrive(uid)
        mb_status = mb.get("status")
        platform = (mb.get("platform") or "").upper()
        if mb_status != ACTIVE_STATUS:
            mail_stage.stop(uid, "export:not_active", detail=f"status={mb_status!r}")
            mail_rows.append({"uid": uid, "result": "stopped", "reason": "export:not_active"})
            continue
        if platform not in PLATFORM_HOSTS:
            mail_stage.stop(uid, "export:platform_unsupported", detail=f"platform={platform!r}")
            mail_rows.append({"uid": uid, "result": "stopped", "reason": "export:platform_unsupported"})
            continue
        mail_stage.pass_on(uid)
        mail_rows.append({"uid": uid, "result": "passed", "reason": None})
        survivors.append({"uid": uid, "mailbox": mb})

    csv_rows: list[dict] = []
    cred_rows: list[dict] = []
    for item in survivors:
        uid, mb = item["uid"], item["mailbox"]
        cred_stage.arrive(uid)
        platform = (mb.get("platform") or "").upper()
        try:
            creds = client.show_credentials(mb.get("uid"))
        except Exception as e:
            cred_stage.stop(uid, "export:api_error", detail=str(e))
            cred_rows.append({"uid": uid, "result": "stopped", "reason": "export:api_error"})
            continue
        if creds.get("error"):
            cred_stage.stop(uid, "export:api_error",
                            detail=str(creds.get("message") or "error: true"))
            cred_rows.append({"uid": uid, "result": "stopped", "reason": "export:api_error"})
            continue
        secret = credential_secret(platform, creds)
        if not secret:
            cred_stage.stop(uid, "export:no_credentials", detail="")
            cred_rows.append({"uid": uid, "result": "stopped", "reason": "export:no_credentials"})
            continue
        cred_stage.pass_on(uid)
        cred_rows.append({"uid": uid, "result": "passed", "reason": None})
        csv_rows.append(build_row(mb, secret, daily_limit=daily_limit,
                                  daily_limit_google=daily_limit_google,
                                  daily_limit_microsoft=daily_limit_microsoft))

    wrote_path = None
    if write and csv_rows:
        resolved = _resolve(out_path)
        if not _gitignore_guard(out_path):
            print(f"refusing to write {out_path}: it is not gitignored, "
                  f"and this file holds SMTP/IMAP passwords", file=sys.stderr)
        else:
            write_csv(csv_rows, resolved)
            wrote_path = resolved

    print(f"mailboxes: {len(mail_rows)} listed, {len(survivors)} active+supported, "
          f"{len(mail_rows) - len(survivors)} stopped")
    for row in mail_rows:
        if row["result"] == "stopped":
            print(f"  {row['uid']}  stopped  {row['reason']}")
    print(f"credentials: {len(cred_rows)} arrived, {len(csv_rows)} passed, "
          f"{len(cred_rows) - len(csv_rows)} stopped")
    for row in cred_rows:
        if row["result"] == "stopped":
            print(f"  {row['uid']}  stopped  {row['reason']}")
    if write and csv_rows:
        print(f"wrote {len(csv_rows)} row(s) to {wrote_path or out_path}"
              + ("" if wrote_path else "  (refused — see stderr)"))
    else:
        print(f"dry run: would write {len(csv_rows)} row(s) to {out_path} — pass --write to export")

    ended = now_iso()
    _, report = write_report(
        tool=TOOL, label=label, ledger=led, started=started, ended=ended,
        applied=write and bool(wrote_path),
        extra={
            "workspace_status_filter": status_filter or "",
            "listed": len(mail_rows),
            "mailboxes_passed": len(survivors),
            "credentials_passed": len(csv_rows),
            "written": len(csv_rows) if (write and wrote_path) else 0,
            "out_path": out_path,
            "dry_run": not (write and bool(wrote_path)),
        },
        directory=directory,
    )
    if not report.get("balanced", True):
        print(led.render(), file=sys.stderr)
        return 1, report
    return 0, report


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)

    if argv and argv[0] == "--selftest":
        from . import test_inboxkit_export
        return test_inboxkit_export.main()

    parser = argparse.ArgumentParser(prog="python3 -m tools.ingest.inboxkit_export")
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--status", default=None,
                        help="InboxKit status filter to send to the list call "
                             "(e.g. active); this module only ever PASSES 'active' "
                             "rows regardless of this filter")
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--daily-limit", type=int, default=None,
                        help="uniform daily_limit for every exported row; unchanged "
                             "default behaviour whenever neither --daily-limit-google "
                             "nor --daily-limit-microsoft is given")
    parser.add_argument("--daily-limit-google", type=int, default=None,
                        help="overrides --daily-limit for GOOGLE-platform mailboxes only "
                             "(adopted plan default: 10)")
    parser.add_argument("--daily-limit-microsoft", type=int, default=None,
                        help="overrides --daily-limit for MICROSOFT-platform mailboxes only "
                             "(adopted plan default: 5)")
    parser.add_argument("--label", default=None)
    parser.add_argument("--write", action="store_true",
                        help="actually write the CSV; without this the run reports "
                             "what it would export and writes nothing")
    args = parser.parse_args(argv)

    api_key = os.environ.get("INBOXKIT_API_KEY")
    if not api_key:
        print("INBOXKIT_API_KEY not set in the environment", file=sys.stderr)
        return 2

    # `run_export` itself refuses to write a non-gitignored `--out` path
    # (same guard `fleet.main` runs on its INPUT csv, mirrored here on the
    # path THIS module writes) — nothing else to check before it runs.
    client = InboxKitClient(api_key=api_key, workspace=args.workspace)
    code, _ = run_export(client, status_filter=args.status, daily_limit=args.daily_limit,
                         daily_limit_google=args.daily_limit_google,
                         daily_limit_microsoft=args.daily_limit_microsoft,
                         label=args.label, out_path=args.out, write=args.write)
    return code


if __name__ == "__main__":
    sys.exit(main())
