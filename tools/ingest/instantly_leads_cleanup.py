"""
instantly_leads_cleanup — free workspace lead slots by exporting every lead of
every non-PM Completed/Paused campaign to CSV, then (later, separately)
deleting them.

Why this exists: the workspace lead cap is a wall the outbound loop hits in
about ten working days at 600 new sends a day (`06-instantly-dispatch.md`).
Old-niche campaigns (Solar, HVAC, Dental, ...) are done or paused and just sit
on the cap. Attio already holds the history, so Instantly's copy of those
leads is disposable — but only after it is on disk. Export is the whole job
of this file; delete is implemented and wired behind its own flag, but this
package never runs it. The orchestrator runs `--delete` once it has checked
the counts in the run report this file writes.

    python3 -m tools.ingest.instantly_leads_cleanup             # dry run: select + count
    python3 -m tools.ingest.instantly_leads_cleanup --apply     # writes the CSVs
    python3 -m tools.ingest.instantly_leads_cleanup --delete    # never run here
    python3 -m tools.ingest.instantly_leads_cleanup --selftest  # fixtures, no network
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
import tempfile
import urllib.error
import urllib.request
from collections.abc import Iterator
from datetime import date, datetime, timezone
from pathlib import Path

from .instantly import InstantlyProvider

try:
    from .ledger import Ledger, LedgerError  # type: ignore
except ImportError:
    # WP1's shared ledger may not exist in this worktree yet. Mirrors just
    # enough of the real `Ledger`/`Stage` shape (`ledger.py`: one `Ledger`
    # per tool, `.stage(name)` hands back a `Stage` with `arrive`/`pass_on`/
    # `stop`/`balance`/`to_dict`, closed per-stage reason vocabularies, fail
    # closed on an unknown reason) so calling code never has to branch on
    # which one is active.
    class LedgerError(Exception):  # type: ignore[no-redef]
        pass

    class _FallbackStage:
        def __init__(self, name: str, allowed: frozenset[str]) -> None:
            self.name = name
            self.allowed = allowed
            self._arrived: dict[str, None] = {}
            self._passed: dict[str, None] = {}
            self._stopped: list[dict] = []

        def arrive(self, rows) -> None:
            items = [rows] if isinstance(rows, (str, dict)) else list(rows)
            for row in items:
                rid = row if isinstance(row, str) else row.get("id")
                if rid in self._arrived:
                    raise LedgerError(f"{self.name}: row {rid} arrived twice")
                self._arrived[rid] = None

        def pass_on(self, row) -> None:
            rid = row if isinstance(row, str) else row.get("id")
            if rid not in self._arrived:
                raise LedgerError(f"{self.name}: row {rid} passed but never arrived")
            self._passed[rid] = None

        def stop(self, row, reason: str, detail: str = "") -> None:
            rid = row if isinstance(row, str) else row.get("id")
            if rid not in self._arrived:
                raise LedgerError(f"{self.name}: row {rid} stopped but never arrived")
            if self.allowed and reason not in self.allowed:
                raise LedgerError(f"{self.name}: '{reason}' is not in the closed reason list")
            self._stopped.append({"id": rid, "reason": reason, "detail": detail})

        def balance(self) -> None:
            if len(self._arrived) != len(self._passed) + len(self._stopped):
                raise LedgerError(f"{self.name}: does not balance")

        def to_dict(self) -> dict:
            return {"name": self.name, "arrived": len(self._arrived),
                     "passed": len(self._passed), "stopped": list(self._stopped)}

    class Ledger:  # type: ignore[no-redef]
        def __init__(self, tool: str, vocabulary: dict[str, frozenset] | None = None,
                     flag_vocabulary: dict[str, frozenset] | None = None) -> None:
            self.tool = tool
            self._vocabulary = vocabulary or {}
            self._stages: dict[str, _FallbackStage] = {}

        def stage(self, name: str, input: str | None = None) -> _FallbackStage:
            if name not in self._stages:
                self._stages[name] = _FallbackStage(name, self._vocabulary.get(name, frozenset()))
            return self._stages[name]

        def balance(self) -> None:
            for s in self._stages.values():
                s.balance()

        def balanced(self) -> bool:
            try:
                self.balance()
                return True
            except LedgerError:
                return False

        def to_dict(self) -> list[dict]:
            return [s.to_dict() for s in self._stages.values()]


REPO_ROOT = Path(__file__).resolve().parents[2]
EXPORT_DIR = REPO_ROOT / "context/research/data/instantly-exports"
RUNS_DIR = Path(__file__).resolve().parent / "runs"

# This tool's own closed reason vocabulary (context/process/e2e-tests.md §4).
# It does not live in tools/ingest/reasons.py: that file's own docstring
# scopes it to the ingest and dispatch *stations*, and this cleanup is a
# separate, one-off tool sharing the directory — but see the open issue in
# this unit's writeup if a maintainer later wants everything in one registry.
VOCABULARY: dict[str, frozenset[str]] = {
    "select": frozenset({"select:pm_lane", "select:status_not_done", "select:tab_drift"}),
    "export": frozenset({"export:fetch_failed", "export:count_mismatch"}),
    "delete": frozenset({"delete:not_found", "delete:api_error", "delete:skipped_not_exported"}),
    # One row per TARGET CAMPAIGN (not per lead) so a whole campaign refused
    # by --delete leaves a ledger row and a reason instead of silently
    # touching nothing. "arrived" here is a campaign id, not a lead id.
    "delete_campaigns": frozenset({
        "delete:pm_keep_list", "delete:not_exported", "delete:count_mismatch",
        # Luka's 2026-09-15 go covered the NON-PM lists only ("delete the 15k
        # non pm leads"); the three PM-niche lists are kept by exact name via
        # --keep, and the refusal is a ledger row like every other refusal.
        "delete:kept_by_name",
    }),
}

# The slash matters: 'PM/2026-09/podcast-invite' is kept, 'PM list all in
# one' is not — that is a Close-era list name that happens to start with
# "PM" but carries no lane structure.
PM_PREFIXES = ("Ops/", "Leasing/", "Maintenance/", "PM/",
               "sales/", "podcast/", "mentorship/", "content/")

# Instantly campaign status codes (verified against `06-instantly-dispatch.md`
# and `04-decision-layer.md`): 0 Draft, 1 Active, 2 Paused, 3 Completed.
STATUS_PAUSED = 2
STATUS_COMPLETED = 3
DONE_STATUSES = {STATUS_PAUSED, STATUS_COMPLETED}

# Pinned first regardless of the alphabetical union, because these are the
# columns a human opens the file to find first.
PINNED_COLUMNS = ("id", "email", "campaign", "first_name", "last_name", "company_name")

# Today's expected shape (2026-09-14), per the unit spec — a sanity check on
# the selection rule's output, never a substitute for it.
EXPECTED_TARGET_COUNT = 14
EXPECTED_TARGET_LEADS = 18083


def _pm_campaign_ids() -> set[str]:
    """The PM-lane campaign ids — since 2026-09-15 the 35 rows of the
    Campaigns tab, via `instantly_setup.pm_campaigns()` (hardcoded ten as
    its offline fallback) — so the keep-list has a single source of truth. Imported lazily —
    never at module load — so `--selftest` and `py_compile` don't need that
    file to exist; only a live select/export/delete run does."""
    from .instantly_setup import pm_campaigns  # noqa: PLC0415
    return set(pm_campaigns())


# ───────────────────────────────────────────────────────────────── Instantly

class FetchFailed(RuntimeError):
    """A campaign's lead pages could not be read to the end."""


class CleanupClient(InstantlyProvider):
    """The two Instantly calls this cleanup needs beyond the base client.

    This tool is Instantly-only by design — its reason to exist is the 25k
    workspace lead cap, which has no equivalent to guard against on a
    provider with no such cap (`context/process/10-smartlead-migration.md`
    §1.7) — so it subclasses `InstantlyProvider` directly rather than going
    through `provider.get()`."""

    def leads_in_campaign(self, campaign_id: str) -> Iterator[dict]:
        """Page /leads/list for one campaign. GOTCHA (same as
        `Instantly.leads_by_email`): Instantly returns `next_starting_after`
        on every non-empty page, including the last, so a short page is the
        stop condition — checking the cursor field would cost one extra,
        empty request per campaign for nothing. A repeated cursor means the
        API is looping us; that is a fetch failure, not a done page."""
        limit = 100
        cursor: str | None = None
        seen: set[str] = set()
        while True:
            body: dict = {"campaign": campaign_id, "limit": limit}
            if cursor:
                body["starting_after"] = cursor
            try:
                page = self._request("POST", "/leads/list", body)
            except (TimeoutError, OSError) as e:
                raise FetchFailed(f"socket error while paging campaign {campaign_id}: {e}") from None
            items = page.get("items") or []
            if not items:
                return
            yield from items
            if len(items) < limit:
                return
            next_cursor = items[-1].get("id")
            if not next_cursor or next_cursor in seen:
                raise FetchFailed(
                    f"cursor repeated or missing while paging campaign {campaign_id}"
                )
            seen.add(next_cursor)
            cursor = next_cursor

    def delete_lead(self, lead_id: str) -> bool:
        """DELETE /api/v2/leads/{id}. VERIFIED: no Content-Type header, no
        body — sending Content-Type: application/json makes the API reject
        the (correctly) empty body with FST_ERR_CTP_EMPTY_JSON_BODY. Without
        that header a bogus id 404s cleanly ("Lead not found"), which is how
        a False return here is told apart from a real API error. There is no
        bulk-delete route; this is one request per lead, always.

        In dry_run: count and return without a request."""
        if self.dry_run:
            return True
        req = urllib.request.Request(
            f"https://api.instantly.ai/api/v2/leads/{lead_id}",
            method="DELETE",
            headers={"Authorization": f"Bearer {self.api_key}",
                     "User-Agent": "gtm-hub-dispatch/1.0"},
        )
        try:
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    r.read()
            except TimeoutError:
                # A READ timeout surfaces as a bare TimeoutError, not a
                # URLError (verified 2026-09-15: one crashed the whole run
                # with nothing checkpointed). One retry after a pause; a
                # second timeout is this lead's delete:api_error, never the
                # run's.
                time.sleep(2)
                with urllib.request.urlopen(req, timeout=60) as r:
                    r.read()
            return True
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return False
            raise RuntimeError(
                f"instantly DELETE /leads/{lead_id} -> {e.code}: "
                f"{e.read()[:300].decode(errors='replace')}"
            ) from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            # Broader than HTTPError: a socket timeout or connection drop
            # raises one of these instead, and it must not crash the run
            # mid-loop — run_delete's own `except RuntimeError` is what turns
            # this into a `delete:api_error` stop and keeps going to the next
            # lead.
            raise RuntimeError(
                f"instantly DELETE /leads/{lead_id} -> network error: {getattr(e, 'reason', e)}"
            ) from None


# ───────────────────────────────────────────────────────────────── selection

def classify(campaign: dict, pm_ids: set[str]) -> tuple[bool, str | None]:
    """Is this campaign an export target? The PM keep-list is checked before
    status, on purpose: a Draft PM campaign must land in `select:pm_lane`,
    never `select:status_not_done` — a PM campaign's status is nobody's
    business here, only its lane is."""
    cid = campaign.get("id")
    name = campaign.get("name") or ""
    status = campaign.get("status")
    in_keep_list = cid in pm_ids
    in_prefix = name.startswith(PM_PREFIXES)
    if in_keep_list != in_prefix:
        return False, "select:tab_drift"
    if in_keep_list:  # and in_prefix, by construction above
        return False, "select:pm_lane"
    if status not in DONE_STATUSES:
        return False, "select:status_not_done"
    return True, None


def run_select(ledger: Ledger, campaigns: list[dict], pm_ids: set[str]) -> list[dict]:
    """Every workspace campaign arrives; export targets pass; everything else
    stops with a reason. Returns the target campaigns."""
    stage = ledger.stage("select")
    stage.arrive([c.get("id") for c in campaigns])
    targets: list[dict] = []
    for c in campaigns:
        cid, name = c.get("id"), c.get("name") or ""
        ok, reason = classify(c, pm_ids)
        if ok:
            stage.pass_on(cid)
            targets.append(c)
        else:
            stage.stop(cid, reason, detail=name)
    return targets


# ───────────────────────────────────────────────────────────────────── export

def slugify(name: str) -> str:
    """Lowercase, collapse every run of non-alphanumerics to one '-', strip
    the ends. 'DONE/ PM company list' -> 'done-pm-company-list';
    'ZZ TEST - crm@ BCC verification' -> 'zz-test-crm-bcc-verification'."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def flatten(value: dict, prefix: str = "") -> dict:
    """One flat dict per lead: a nested dict is walked all the way down,
    dotting keys as it goes ('payload.firstName', 'status_summary.lastStep.
    from'); a list — or a dict living inside a list — is left alone and
    stringified with a compact `json.dumps`, since CSV has no way to nest."""
    out: dict = {}
    for k, v in value.items():
        key = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            out.update(flatten(v, key))
        elif isinstance(v, list):
            out[key] = json.dumps(v, separators=(",", ":"), default=str)
        else:
            out[key] = v
    return out


def build_header(flat_rows: list[dict]) -> list[str]:
    """The sorted union of every key across the campaign's leads, with the
    six identifying columns pinned first when they occur. A 0-lead campaign
    has no keys to union, so it gets exactly the pinned columns — a
    header-only file is still a real, openable CSV."""
    if not flat_rows:
        return list(PINNED_COLUMNS)
    keys: set[str] = set()
    for row in flat_rows:
        keys.update(row.keys())
    pinned = [k for k in PINNED_COLUMNS if k in keys]
    rest = sorted(k for k in keys if k not in PINNED_COLUMNS)
    return pinned + rest


def write_csv(path: Path, flat_rows: list[dict], header: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)  # default dialect: commas, quotes, newlines all ride fine
        w.writerow(header)
        for row in flat_rows:
            w.writerow([row.get(h, "") for h in header])


def slug_for(name: str, campaign_id: str, used: dict[str, str]) -> str:
    """Slug, disambiguated against every slug already used this run."""
    slug = slugify(name)
    if slug in used and used[slug] != campaign_id:
        slug = f"{slug}-{campaign_id[:8]}"
    used.setdefault(slug, campaign_id)
    return slug


def _export_path_str(path: Path) -> str:
    try:
        return str(path.relative_to(REPO_ROOT))
    except ValueError:
        return str(path)  # out_dir outside the repo (selftest fixtures)


# ─────────────────────────────────────────────────────────── export manifest
#
# `run_export` disambiguates a colliding slug with `slug_for` (the id's first
# 8 chars appended); `run_delete` runs in a separate invocation with no
# memory of that run's `used_slugs`, and re-deriving the filename with plain
# `slugify` disagrees the moment two campaigns collide. The manifest is the
# single source of truth for "which file did THIS campaign id export to" —
# written by export, only ever read (never recomputed) by delete.

MANIFEST_FILENAME = "_manifest.json"


def _manifest_path(out_dir: Path) -> Path:
    return out_dir / MANIFEST_FILENAME


def _load_manifest(out_dir: Path) -> dict[str, dict]:
    path = _manifest_path(out_dir)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_manifest(out_dir: Path, updates: dict[str, dict]) -> None:
    """Read-modify-write: a campaign exported in an earlier run and not
    re-exported this time must stay resolvable by --delete."""
    path = _manifest_path(out_dir)
    manifest = _load_manifest(out_dir)
    manifest.update(updates)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True))


def run_export(
    ledger: Ledger,
    client: CleanupClient,
    targets: list[dict],
    analytics_by_id: dict[str, dict],
    *,
    apply: bool,
    out_dir: Path,
) -> list[dict]:
    """Export every target campaign. Dry run reports the planned path and the
    analytics count only — no fetch, no file, nothing to verify yet, so every
    target simply passes as 'planned'. `--apply` is the only thing that
    fetches, writes, and checks rows-written against `leads_count`."""
    stage = ledger.stage("export")
    stage.arrive([c.get("id") for c in targets])
    results: list[dict] = []
    used_slugs: dict[str, str] = {}
    manifest_updates: dict[str, dict] = {}
    for c in targets:
        cid, name, status = c.get("id"), c.get("name") or "", c.get("status")
        expected = (analytics_by_id.get(cid) or {}).get("leads_count", 0)
        slug = slug_for(name, cid, used_slugs)
        path = out_dir / f"{slug}.csv"
        entry = {
            "id": cid, "name": name, "status": status, "leads_count": expected,
            "export_path": _export_path_str(path),
            "rows_written": None, "verified": False, "delete_eligible": False,
        }

        if not apply:
            entry["note"] = "dry run: planned only, nothing fetched or written"
            stage.pass_on(cid)
            results.append(entry)
            continue

        try:
            leads = list(client.leads_in_campaign(cid))
        except (FetchFailed, RuntimeError) as e:
            stage.stop(cid, "export:fetch_failed", detail=str(e))
            entry["note"] = f"fetch failed: {e}"
            results.append(entry)
            continue

        flat_rows = [flatten(lead) for lead in leads]
        header = build_header(flat_rows)
        write_csv(path, flat_rows, header)
        # Recorded regardless of whether the count verifies below — a
        # mismatched export still writes a real file, and --delete's count
        # re-check (not this manifest) is what decides eligibility.
        manifest_updates[cid] = {"filename": path.name, "slug": slug, "name": name}
        rows_written = len(flat_rows)
        entry["rows_written"] = rows_written

        if rows_written == expected:
            entry["verified"] = True
            entry["delete_eligible"] = True
            stage.pass_on(cid)
        else:
            entry["note"] = f"count mismatch: wrote {rows_written}, analytics says {expected}"
            stage.stop(cid, "export:count_mismatch", detail=entry["note"])
        results.append(entry)
    if apply and manifest_updates:
        _save_manifest(out_dir, manifest_updates)
    return results


# ───────────────────────────────────────────────────────────────────── delete
#
# Implemented, wired behind --delete, never invoked by this package. The
# orchestrator runs it after reading this file's run report.

def _read_exported_ids(csv_path: Path) -> list[str]:
    with csv_path.open(newline="", encoding="utf-8") as f:
        return [row["id"] for row in csv.DictReader(f) if row.get("id")]


def run_delete(
    ledger: Ledger,
    client: CleanupClient,
    targets: list[dict],
    analytics_by_id: dict[str, dict],
    pm_ids: set[str],
    run_report_path: Path,
    run_report: dict,
    *,
    out_dir: Path = EXPORT_DIR,
    checkpoint_every: int = 500,
    keep_names: frozenset[str] = frozenset(),
    workers: int = 6,
) -> list[dict]:
    """Delete only ids read back from each campaign's own CSV, and account for
    every TARGET CAMPAIGN, not just every lead. Every campaign "arrives" at
    the `delete_campaigns` stage; it is refused with a reason (never a bare
    `continue`) when it is on the PM keep-list, when the export manifest has
    no entry for it (never exported, or exported to a file since removed),
    or when the CSV's row count no longer matches a freshly re-read
    `leads_count` — that re-read is a count, not a lead id, so it does not
    violate "never ids fetched fresh". A refused campaign gets a row in the
    returned per-campaign results too, so the run report can say "refused,
    N still on the cap" instead of looking identical to "deleted N".

    The CSV a campaign reads from comes from the export manifest
    (`_load_manifest`), never a freshly recomputed `slugify(name)` — that
    recomputation is what silently disagreed with `run_export`'s own
    collision-disambiguated filename the moment two campaign names slugified
    the same way.

    For an eligible campaign we do take one more fresh look, at the live id
    set, but only to catch drift: a lead Instantly now holds that the CSV
    never captured is flagged `delete:skipped_not_exported` and left alone —
    it is never a deletion candidate. The ids we actually call delete on are
    always exactly the CSV's.

    A campaign that reaches deletion is marked passed at `delete_campaigns`
    once an attempt was made on it, even if some individual leads failed
    (those failures are their own rows, with their own reasons, at the
    per-lead `delete` stage) — the returned `deletes_done` count is how many
    of that campaign's leads actually went, which is what tells "deleted
    1,749" apart from "attempted, only 500 went before the run stopped".

    The stage is rewritten into `run_report_path` every `checkpoint_every`
    completed deletes so a killed run is resumable from the report alone.
    """
    stage = ledger.stage("delete")
    campaigns_stage = ledger.stage("delete_campaigns")
    campaigns_stage.arrive([c.get("id") for c in targets])
    manifest = _load_manifest(out_dir)
    results: list[dict] = []
    deletes_done = 0

    def _checkpoint() -> None:
        run_report["stages"] = ledger.to_dict()
        run_report_path.write_text(json.dumps(run_report, indent=2))

    for c in targets:
        cid, name = c.get("id"), c.get("name") or ""
        entry = {"id": cid, "name": name, "delete_status": None, "reason": None,
                 "deletes_done": 0, "leads_total": None}

        if cid in pm_ids:
            campaigns_stage.stop(cid, "delete:pm_keep_list", detail=name)
            entry["delete_status"], entry["reason"] = "refused", "delete:pm_keep_list"
            results.append(entry)
            continue  # refuse entirely; never even looked at

        if name in keep_names:
            campaigns_stage.stop(cid, "delete:kept_by_name", detail=name)
            entry["delete_status"], entry["reason"] = "refused", "delete:kept_by_name"
            results.append(entry)
            continue  # kept by exact name on the operator's say-so

        manifest_entry = manifest.get(cid)
        csv_path = out_dir / manifest_entry["filename"] if manifest_entry else None
        if csv_path is None or not csv_path.exists():
            campaigns_stage.stop(cid, "delete:not_exported", detail=name)
            entry["delete_status"], entry["reason"] = "refused", "delete:not_exported"
            results.append(entry)
            continue

        expected = (analytics_by_id.get(cid) or {}).get("leads_count")
        exported_ids = _read_exported_ids(csv_path)
        entry["leads_total"] = len(exported_ids)
        if expected is None or len(exported_ids) != expected:
            # permanently ineligible until a fresh, matching export exists
            detail = f"csv has {len(exported_ids)}, analytics now says {expected}"
            campaigns_stage.stop(cid, "delete:count_mismatch", detail=detail)
            entry["delete_status"], entry["reason"] = "refused", "delete:count_mismatch"
            results.append(entry)
            continue

        exported_set = set(exported_ids)
        try:
            live_ids = {lead.get("id") for lead in client.leads_in_campaign(cid)}
        except (FetchFailed, RuntimeError):
            live_ids = set()  # can't confirm drift; still safe to delete from the CSV
        for extra in live_ids - exported_set:
            stage.arrive(extra)
            stage.stop(extra, "delete:skipped_not_exported", detail=cid)

        campaign_deletes = 0

        def _attempt(lead_id: str):
            # Network only; no ledger access from worker threads. The stage
            # is touched in submission order below, so the law's arithmetic
            # never depends on thread timing.
            try:
                return lead_id, client.delete_lead(lead_id)
            except RuntimeError as e:
                return lead_id, e

        # One request per lead is Instantly's rule; doing them one at a time
        # was ~0.5/s on 2026-09-15 (8 hours for 15k), so a small pool of
        # workers overlaps the round trips. Six stays well under the API's
        # rate limit; the pool is `workers` for the selftest's fakes.
        with ThreadPoolExecutor(max_workers=workers) as pool:
            outcomes = pool.map(_attempt, exported_ids)
            for lead_id, ok in outcomes:
                stage.arrive(lead_id)
                if isinstance(ok, Exception):
                    stage.stop(lead_id, "delete:api_error", detail=str(ok))
                    continue
                self_ok = ok
                if self_ok:
                    stage.pass_on(lead_id)
                    campaign_deletes += 1
                    deletes_done += 1
                else:
                    stage.stop(lead_id, "delete:not_found", detail=cid)
                if deletes_done and deletes_done % checkpoint_every == 0:
                    _checkpoint()

        campaigns_stage.pass_on(cid)
        entry["delete_status"] = "deleted"
        entry["deletes_done"] = campaign_deletes
        results.append(entry)

    return results


def _print_table(campaign_leads_total: int, results: list[dict]) -> None:
    print(f"\nworkspace lead count BEFORE (campaign-held leads only): {campaign_leads_total}")
    print("  no workspace lead-count endpoint exists (GET /workspaces/current has "
          "none, /leads/count 400s); ~53 lead lists hold an unknown extra on top "
          "of this (the 18,712 figure in 06-instantly-dispatch.md implies ~595).\n")
    cols = ("campaign", "status", "lead count", "export path", "rows written")
    widths = [28, 8, 10, 46, 12]
    print("  ".join(c.ljust(w) for c, w in zip(cols, widths)))
    for r in results:
        rows_written = "-" if r["rows_written"] is None else str(r["rows_written"])
        print("  ".join(str(v).ljust(w) for v, w in zip(
            (r["name"][:widths[0]], r["status"], r["leads_count"],
             r["export_path"], rows_written), widths)))
    print()


# ────────────────────────────────────────────────────────────────── selftest
#
# Fixture tier only (context/process/e2e-tests.md §3): one synthetic row per
# known stop reason, run through the real functions, no network. A fake
# client subclasses CleanupClient and overrides only the HTTP-touching
# methods, so the paging/cursor/delete logic under test is the real code.

class _FakePagesClient(CleanupClient):
    """Feeds canned /leads/list pages by campaign id, and canned delete
    outcomes by lead id, by overriding only the HTTP-touching `_request` —
    the real `leads_in_campaign` (cursor, short-page, repeat guard) runs
    unmodified against these fixtures."""

    def __init__(self, pages: dict[str, list[list[dict]]]) -> None:
        super().__init__(api_key="fixture", dry_run=False)
        self._pages = pages  # campaign_id -> list of pages (each a list of leads)
        self._page_idx: dict[str, int] = {}
        self.delete_outcomes: dict[str, str] = {}  # lead_id -> "ok" | "not_found" | "error"
        self.delete_calls: list[str] = []  # every lead_id delete_lead was actually asked to hit

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        if method == "POST" and path == "/leads/list":
            cid = body["campaign"]
            idx = self._page_idx.get(cid, 0)
            pages = self._pages.get(cid, [])
            items = pages[idx] if idx < len(pages) else []
            self._page_idx[cid] = idx + 1
            return {"items": items}
        raise AssertionError(f"selftest fixture got an unexpected request: {method} {path}")

    def delete_lead(self, lead_id: str) -> bool:
        self.delete_calls.append(lead_id)
        outcome = self.delete_outcomes.get(lead_id, "ok")
        if outcome == "not_found":
            return False
        if outcome == "error":
            raise RuntimeError("fixture: instantly DELETE -> 500")
        return True


def _check(label: str, condition: bool, failures: list[str]) -> None:
    print(f"  {'PASS' if condition else 'FAIL'}  {label}")
    if not condition:
        failures.append(label)


def run_selftest() -> bool:
    failures: list[str] = []

    # ---- slugify ----
    print("slugify")
    _check("'DONE/ PM company list' -> 'done-pm-company-list'",
           slugify("DONE/ PM company list") == "done-pm-company-list", failures)
    _check("'ZZ TEST - crm@ BCC verification' -> 'zz-test-crm-bcc-verification'",
           slugify("ZZ TEST - crm@ BCC verification") == "zz-test-crm-bcc-verification",
           failures)
    used: dict[str, str] = {}
    a = slug_for("Solar list", "aaaaaaaa1111", used)
    b = slug_for("Solar list", "bbbbbbbb2222", used)
    _check("colliding names disambiguate with the id's first 8 chars",
           a == "solar-list" and b == "solar-list-bbbbbbbb", failures)

    # ---- flatten ----
    print("flatten")
    lead = {
        "id": "L1", "email": "a@b.com",
        "payload": {"firstName": "Ann"},
        "status_summary": {"lastStep": {"from": "step1"}},
        "tags": ["a", "b"],
    }
    flat = flatten(lead)
    _check("nested dict dots two levels: 'status_summary.lastStep.from'",
           flat.get("status_summary.lastStep.from") == "step1", failures)
    _check("nested dict dots one level: 'payload.firstName'",
           flat.get("payload.firstName") == "Ann", failures)
    _check("a list is compact-json'd, not expanded",
           flat.get("tags") == json.dumps(["a", "b"], separators=(",", ":")), failures)

    # ---- build_header / write_csv, incl. 0-lead header-only file ----
    print("csv header + 0-lead file")
    header_empty = build_header([])
    _check("0 leads -> header is exactly the pinned columns",
           header_empty == list(PINNED_COLUMNS), failures)
    header_full = build_header([{"id": "1", "email": "e", "zeta": "z", "alpha": "a"}])
    _check("pinned columns first, rest sorted alphabetically",
           header_full == ["id", "email", "alpha", "zeta"], failures)

    # two leads whose payload dicts have different keys: header is the sorted
    # union (pinned first), each row gets an empty string for a key it lacks,
    # and payload nests as 'payload.<key>' via flatten — the writer and the
    # flattener exercised together, the way a real export actually runs them.
    lead_a = {"id": "la", "email": "a@x.com", "campaign": "c1",
              "payload": {"firstName": "Ann"}}
    lead_b = {"id": "lb", "email": "b@x.com", "campaign": "c1",
              "payload": {"lastName": "Bell"}}
    two_flat = [flatten(lead_a), flatten(lead_b)]
    two_header = build_header(two_flat)
    _check("union header: pinned first, then the sorted payload.* union",
           two_header == ["id", "email", "campaign",
                          "payload.firstName", "payload.lastName"], failures)
    with tempfile.TemporaryDirectory() as tmp_two:
        two_path = Path(tmp_two) / "two.csv"
        write_csv(two_path, two_flat, two_header)
        with two_path.open(newline="", encoding="utf-8") as f:
            two_rows = list(csv.DictReader(f))
    _check("lead A has its own payload key filled, the other lead's key empty",
           two_rows[0]["payload.firstName"] == "Ann"
           and two_rows[0]["payload.lastName"] == "", failures)
    _check("lead B has its own payload key filled, the other lead's key empty",
           two_rows[1]["payload.lastName"] == "Bell"
           and two_rows[1]["payload.firstName"] == "", failures)

    # ---- select: one fixture row per reason ----
    print("select")
    pm_ids = {"pm-1", "pm-2"}
    campaigns = [
        {"id": "pm-1", "name": "PM/2026-09/podcast-invite", "status": 0},   # pm_lane (Draft!)
        {"id": "not-pm-1", "name": "Solar Company list", "status": STATUS_COMPLETED},  # target
        {"id": "not-pm-2", "name": "HVAC services", "status": 1},          # status_not_done
        {"id": "drift-1", "name": "PM/2026-09/orphan", "status": STATUS_PAUSED},  # prefix, not keep-listed
        {"id": "pm-2", "name": "podcast without slash", "status": STATUS_PAUSED},  # keep-listed, no prefix
        {"id": "not-pm-3", "name": "PM list all in one", "status": STATUS_PAUSED},  # no slash -> target
    ]
    sel_ledger = Ledger("instantly_leads_cleanup_selftest", vocabulary=VOCABULARY)
    targets = run_select(sel_ledger, campaigns, pm_ids)
    sel_stage = sel_ledger.to_dict()[0]
    reasons = {row["id"]: row["reason"] for row in sel_stage["stopped"]}
    _check("balance holds", sel_ledger.balanced(), failures)
    _check("arrived = passed + stopped exactly",
           sel_stage["arrived"] == sel_stage["passed"] + len(sel_stage["stopped"]), failures)
    _check("Draft PM campaign -> select:pm_lane, never status_not_done",
           reasons.get("pm-1") == "select:pm_lane", failures)
    _check("Active non-PM campaign -> select:status_not_done",
           reasons.get("not-pm-2") == "select:status_not_done", failures)
    _check("prefix without keep-list id -> select:tab_drift",
           reasons.get("drift-1") == "select:tab_drift", failures)
    _check("keep-list id without prefix -> select:tab_drift",
           reasons.get("pm-2") == "select:tab_drift", failures)
    _check("no-slash 'PM list all in one' is a target, not pm_lane",
           any(c["id"] == "not-pm-3" for c in targets), failures)
    _check("Completed non-PM campaign is a target",
           any(c["id"] == "not-pm-1" for c in targets), failures)
    _check("an unregistered reason is refused, not silently accepted",
           _raises_ledger_error(lambda: sel_ledger.stage("select").stop("not-pm-1", "select:bogus")),
           failures)

    # ---- select: the literal names/statuses from the unit spec ----
    print("select (literal fixtures)")
    pm_ids2 = {"ops-1", "podcast-1"}
    campaigns2 = [
        {"id": "solar-1", "name": "Solar Company list", "status": STATUS_PAUSED},
        {"id": "done-1", "name": "DONE/ PM company list", "status": STATUS_PAUSED},
        {"id": "zztest-1", "name": "ZZ TEST - crm@ BCC verification", "status": STATUS_PAUSED},
        {"id": "podcast-1", "name": "PM/2026-09/podcast-invite", "status": STATUS_PAUSED},
        {"id": "ops-1", "name": "Ops/l3/ops-leader/11-250/owner-reporting", "status": 0},
    ]
    sel_ledger2 = Ledger("instantly_leads_cleanup_selftest2", vocabulary=VOCABULARY)
    targets2 = run_select(sel_ledger2, campaigns2, pm_ids2)
    sel_stage2 = sel_ledger2.to_dict()[0]
    reasons2 = {row["id"]: row["reason"] for row in sel_stage2["stopped"]}
    target_ids2 = {c["id"] for c in targets2}
    _check("literal fixtures balance", sel_ledger2.balanced(), failures)
    _check("'Solar Company list' status 2 -> selected",
           "solar-1" in target_ids2, failures)
    _check("'DONE/ PM company list' status 2 -> selected",
           "done-1" in target_ids2, failures)
    _check("'ZZ TEST - crm@ BCC verification' status 2 -> selected",
           "zztest-1" in target_ids2, failures)
    _check("'PM/2026-09/podcast-invite' status 2 -> select:pm_lane, never exported",
           reasons2.get("podcast-1") == "select:pm_lane" and "podcast-1" not in target_ids2,
           failures)
    _check("'.../owner-reporting' status 0 (Draft) -> select:pm_lane exactly once, "
           "never select:status_not_done",
           reasons2.get("ops-1") == "select:pm_lane" and "ops-1" not in target_ids2,
           failures)

    # ---- csv round-trip: comma, double quote, and a newline in one field ----
    print("csv round-trip")
    with tempfile.TemporaryDirectory() as tmp_csv:
        tricky = 'summary with, a comma, a "quote" and\na newline'
        rows = [{"id": "r1", "email": "r1@x.com", "note": tricky}]
        header = build_header(rows)
        path = Path(tmp_csv) / "tricky.csv"
        write_csv(path, rows, header)
        with path.open(newline="", encoding="utf-8") as f:
            read_back = list(csv.reader(f))
        note_idx = header.index("note")
        _check("a value with a comma, a quote and a newline round-trips identically",
               read_back[1][note_idx] == tricky, failures)

    # ---- pagination: a real multi-page success (100, 100, 37 -> 237) ----
    print("pagination (success)")
    page1 = [{"id": f"p{n}"} for n in range(100)]
    page2 = [{"id": f"p{100 + n}"} for n in range(100)]
    page3 = [{"id": f"p{200 + n}"} for n in range(37)]
    pag_client = _FakePagesClient({"pag-1": [page1, page2, page3]})
    pag_rows = list(pag_client.leads_in_campaign("pag-1"))
    pag_ids = [r["id"] for r in pag_rows]
    _check("pages of 100, 100, 37 -> 237 rows total", len(pag_rows) == 237, failures)
    _check("no duplicate ids across the three pages",
           len(set(pag_ids)) == len(pag_ids), failures)
    _check("the short (37) page ends the loop with no extra request",
           pag_client._page_idx["pag-1"] == 3, failures)

    # ---- export: pass, count_mismatch, fetch_failed, 0-lead pass ----
    print("export")
    with tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        exp_targets = [
            {"id": "ok-1", "name": "Solar Company list", "status": STATUS_COMPLETED},
            {"id": "short-1", "name": "HVAC services", "status": STATUS_COMPLETED},
            {"id": "fail-1", "name": "Dental list", "status": STATUS_PAUSED},
            {"id": "zero-1", "name": "ZZ TEST - crm@ BCC verification", "status": STATUS_PAUSED},
        ]
        analytics_by_id = {
            "ok-1": {"leads_count": 2},
            "short-1": {"leads_count": 5},   # will only get 2 back -> mismatch
            "fail-1": {"leads_count": 1},
            "zero-1": {"leads_count": 0},
        }
        pages = {
            "ok-1": [[{"id": "l1", "email": "a@x.com", "campaign": "ok-1"},
                      {"id": "l2", "email": "b@x.com", "campaign": "ok-1"}]],
            "short-1": [[{"id": "l3", "email": "c@x.com", "campaign": "short-1"},
                         {"id": "l4", "email": "d@x.com", "campaign": "short-1"}]],
            # Two full (len==100) pages whose last id repeats: the real
            # leads_in_campaign only checks the repeat guard once a page
            # comes back full, so this exercises that guard, not the
            # short-page stop condition.
            "fail-1": [
                [{"id": f"l{n}"} for n in range(100)],
                [{"id": f"m{n}"} for n in range(99)] + [{"id": "l99"}],
            ],
            "zero-1": [[]],
        }
        client = _FakePagesClient(pages)
        exp_ledger = Ledger("instantly_leads_cleanup_selftest_export", vocabulary=VOCABULARY)
        results = run_export(exp_ledger, client, exp_targets, analytics_by_id,
                              apply=True, out_dir=out_dir)
        by_id = {r["id"]: r for r in results}
        exp_stage = exp_ledger.to_dict()[0]
        _check("export balance holds", exp_ledger.balanced(), failures)
        _check("export stage arrived = passed + stopped exactly",
               exp_stage["arrived"] == exp_stage["passed"] + len(exp_stage["stopped"]), failures)
        _check("matching count verifies and is delete-eligible",
               by_id["ok-1"]["verified"] and by_id["ok-1"]["delete_eligible"], failures)
        short_path = out_dir / f"{slugify('HVAC services')}.csv"
        _check("short fetch -> export:count_mismatch, CSV still written",
               by_id["short-1"]["rows_written"] == 2
               and not by_id["short-1"]["delete_eligible"]
               and short_path.exists(), failures)
        _check("repeated cursor across two full pages -> export:fetch_failed",
               by_id["fail-1"]["rows_written"] is None, failures)
        _check("0 expected leads -> header-only file, counts as a pass",
               by_id["zero-1"]["verified"] and by_id["zero-1"]["rows_written"] == 0,
               failures)
        zero_path = out_dir / f"{slugify('ZZ TEST - crm@ BCC verification')}.csv"
        _check("header-only file has exactly the pinned header row",
               zero_path.read_text().splitlines()[0].split(",") == list(PINNED_COLUMNS),
               failures)

        # ---- delete: not_found, api_error, skipped_not_exported, pm refusal ----
        print("delete")
        write_csv(out_dir / "keep-1.csv",
                  [{"id": "d1", "email": "d1@x.com", "campaign": "keep-1"},
                   {"id": "d2", "email": "d2@x.com", "campaign": "keep-1"}],
                  list(PINNED_COLUMNS))
        # A real --delete never recomputes this filename with slugify — it
        # reads it from the manifest run_export writes. Populate that
        # manifest by hand here since this CSV was written directly.
        _save_manifest(out_dir, {"keep-1": {"filename": "keep-1.csv"}})
        del_analytics = {"keep-1": {"leads_count": 2}, "pm-skip": {"leads_count": 9},
                         "kept-1": {"leads_count": 4}}
        del_targets = [
            {"id": "keep-1", "name": "keep 1", "status": STATUS_COMPLETED},
            {"id": "pm-skip", "name": "PM/x", "status": STATUS_PAUSED},
            # not on the PM keep-list, but named on the command line via --keep
            {"id": "kept-1", "name": "PM list all in one", "status": STATUS_PAUSED},
        ]
        del_client = _FakePagesClient({"keep-1": [[{"id": "d1"}, {"id": "d2"}, {"id": "d3"}]]})
        del_client.delete_outcomes = {"d1": "ok", "d2": "not_found"}
        del_ledger = Ledger("instantly_leads_cleanup_selftest_delete", vocabulary=VOCABULARY)
        run_report: dict = {"stages": []}
        del_results = run_delete(del_ledger, del_client, del_targets, del_analytics, {"pm-skip"},
                                  out_dir / "report.json", run_report, out_dir=out_dir,
                                  checkpoint_every=500,
                                  keep_names=frozenset({"PM list all in one"}))
        del_by_id = {r["id"]: r for r in del_results}
        del_stage = del_ledger.to_dict()[0]
        del_campaigns_stage = del_ledger.to_dict()[1]
        del_reasons = {row["id"]: row["reason"] for row in del_stage["stopped"]}
        del_campaign_reasons = {row["id"]: row["reason"] for row in del_campaigns_stage["stopped"]}
        _check("delete balance holds", del_ledger.balanced(), failures)
        _check("delete stage arrived = passed + stopped exactly",
               del_stage["arrived"] == del_stage["passed"] + len(del_stage["stopped"]), failures)
        _check("PM campaign's 9 leads never enter the per-lead delete stage (only keep-1's 3 do)",
               del_stage["arrived"] == 3, failures)
        _check("d2 already gone -> delete:not_found", del_reasons.get("d2") == "delete:not_found",
               failures)
        _check("d3 lives in Instantly but never exported -> delete:skipped_not_exported",
               del_reasons.get("d3") == "delete:skipped_not_exported", failures)
        _check("d1 counted in passed, not stopped",
               del_stage["passed"] == 1 and "d1" not in del_reasons, failures)
        _check("d3 (skipped_not_exported) is never sent to DELETE",
               "d3" not in del_client.delete_calls, failures)
        _check("a campaign named with --keep is refused delete:kept_by_name",
               del_campaign_reasons.get("kept-1") == "delete:kept_by_name", failures)
        _check("the --keep campaign's 4 leads never enter the per-lead delete stage",
               del_stage["arrived"] == 3, failures)
        _check("the PM campaign's leads never reach delete_lead at all",
               del_client.delete_calls == ["d1", "d2"], failures)
        _check("delete_campaigns stage: PM campaign gets a row and a reason, not silence",
               del_campaign_reasons.get("pm-skip") == "delete:pm_keep_list", failures)
        _check("delete_campaigns stage: keep-1 attempted (passed), pm-skip and kept-1 refused (stopped)",
               (del_campaigns_stage["passed"], len(del_campaigns_stage["stopped"])) == (1, 2),
               failures)
        _check("run_delete's report entry distinguishes deleted from refused",
               (del_by_id["keep-1"]["delete_status"], del_by_id["keep-1"]["deletes_done"],
                del_by_id["pm-skip"]["delete_status"], del_by_id["pm-skip"]["reason"])
               == ("deleted", 1, "refused", "delete:pm_keep_list"), failures)

        # ---- delete refusals: no export manifest entry, and a CSV/analytics
        # count mismatch — both must leave a row + reason, never a bare skip
        print("delete refusals (not exported / count mismatch)")
        no_csv_client = _FakePagesClient({})
        no_csv_ledger = Ledger("instantly_leads_cleanup_selftest_no_csv", vocabulary=VOCABULARY)
        no_csv_results = run_delete(
            no_csv_ledger, no_csv_client,
            [{"id": "no-csv-1", "name": "never exported", "status": STATUS_COMPLETED}],
            {"no-csv-1": {"leads_count": 5}}, set(), out_dir / "report3.json",
            {"stages": []}, out_dir=out_dir, checkpoint_every=500)
        no_csv_stage = no_csv_ledger.to_dict()[0]
        no_csv_campaigns_stage = no_csv_ledger.to_dict()[1]
        _check("--delete with no manifest entry: refused, nothing arrives at the per-lead stage",
               no_csv_stage["arrived"] == 0, failures)
        _check("--delete with no manifest entry: zero DELETE calls",
               no_csv_client.delete_calls == [], failures)
        _check("--delete with no manifest entry: campaign row stopped with delete:not_exported",
               no_csv_campaigns_stage["stopped"][0]["reason"] == "delete:not_exported", failures)
        _check("--delete with no manifest entry: the report says refused, not silence",
               no_csv_results[0] == {"id": "no-csv-1", "name": "never exported",
                                     "delete_status": "refused", "reason": "delete:not_exported",
                                     "deletes_done": 0, "leads_total": None}, failures)

        write_csv(out_dir / "mismatch-1.csv",
                  [{"id": "m1", "email": "m1@x.com", "campaign": "mismatch-1"}],
                  list(PINNED_COLUMNS))
        _save_manifest(out_dir, {"mismatch-1": {"filename": "mismatch-1.csv"}})
        mismatch_client = _FakePagesClient({})
        mismatch_ledger = Ledger("instantly_leads_cleanup_selftest_mismatch",
                                  vocabulary=VOCABULARY)
        mismatch_results = run_delete(
            mismatch_ledger, mismatch_client,
            [{"id": "mismatch-1", "name": "mismatch 1", "status": STATUS_COMPLETED}],
            {"mismatch-1": {"leads_count": 99}}, set(), out_dir / "report4.json",
            {"stages": []}, out_dir=out_dir, checkpoint_every=500)
        mismatch_stage = mismatch_ledger.to_dict()[0]
        mismatch_campaigns_stage = mismatch_ledger.to_dict()[1]
        _check("--delete with a CSV row count that disagrees with analytics: refused",
               mismatch_stage["arrived"] == 0, failures)
        _check("--delete with a CSV/analytics mismatch: zero DELETE calls",
               mismatch_client.delete_calls == [], failures)
        _check("--delete with a CSV/analytics mismatch: campaign row stopped with the reason",
               mismatch_campaigns_stage["stopped"][0]["reason"] == "delete:count_mismatch",
               failures)
        _check("--delete with a CSV/analytics mismatch: report shows refused with leads_total",
               (mismatch_results[0]["delete_status"], mismatch_results[0]["reason"],
                mismatch_results[0]["leads_total"])
               == ("refused", "delete:count_mismatch", 1), failures)

        # ---- an export:count_mismatch campaign is refused by --delete too ----
        print("delete refusal after export:count_mismatch")
        cm_targets = [{"id": "cm-1", "name": "short count mismatch", "status": STATUS_COMPLETED}]
        cm_analytics = {"cm-1": {"leads_count": 100}}
        cm_client = _FakePagesClient({"cm-1": [[{"id": f"c{n}"} for n in range(98)]]})
        cm_export_ledger = Ledger("instantly_leads_cleanup_selftest_cm_export",
                                   vocabulary=VOCABULARY)
        cm_results = run_export(cm_export_ledger, cm_client, cm_targets, cm_analytics,
                                 apply=True, out_dir=out_dir)
        _check("leads_count 100 but the fetch yields 98 -> export:count_mismatch",
               cm_export_ledger.to_dict()[0]["stopped"][0]["reason"]
               == "export:count_mismatch", failures)
        _check("the CSV is still written despite the mismatch",
               cm_results[0]["rows_written"] == 98
               and (out_dir / f"{slugify('short count mismatch')}.csv").exists(), failures)
        _check("run_export's manifest still records the mismatched file (delete needs it to refuse)",
               _load_manifest(out_dir).get("cm-1", {}).get("filename")
               == f"{slugify('short count mismatch')}.csv", failures)
        cm_delete_ledger = Ledger("instantly_leads_cleanup_selftest_cm_delete",
                                   vocabulary=VOCABULARY)
        cm_delete_results = run_delete(cm_delete_ledger, cm_client, cm_targets, cm_analytics, set(),
                                        out_dir / "report5.json", {"stages": []}, out_dir=out_dir,
                                        checkpoint_every=500)
        cm_delete_stage = cm_delete_ledger.to_dict()[0]
        _check("a count-mismatched export is refused by --delete (nothing arrives at per-lead stage)",
               cm_delete_stage["arrived"] == 0, failures)
        _check("a count-mismatched export: zero DELETE calls", cm_client.delete_calls == [],
               failures)
        _check("a count-mismatched export: the report says refused, not balanced-and-silent",
               cm_delete_results[0]["delete_status"] == "refused", failures)

        # api_error path, isolated so d1/d2 above stay clean
        write_csv(out_dir / "err-1.csv", [{"id": "e1"}], list(PINNED_COLUMNS))
        _save_manifest(out_dir, {"err-1": {"filename": "err-1.csv"}})
        err_client = _FakePagesClient({"err-1": [[]]})
        err_client.delete_outcomes = {"e1": "error"}
        err_ledger = Ledger("instantly_leads_cleanup_selftest_delete_err", vocabulary=VOCABULARY)
        run_delete(
            err_ledger, err_client,
            [{"id": "err-1", "name": "err 1", "status": STATUS_COMPLETED}],
            {"err-1": {"leads_count": 1}}, set(), out_dir / "report2.json",
            {"stages": []}, out_dir=out_dir, checkpoint_every=500)
        err_stage = err_ledger.to_dict()[0]
        _check("api error -> delete:api_error, not silently dropped",
               any(row["reason"] == "delete:api_error" for row in err_stage["stopped"]),
               failures)

        # ---- a network error (not just an HTTP error code) is caught too,
        # never left to crash the run mid-loop. Tested against the REAL
        # `delete_lead` (not the fixture override), by making the one
        # network call it issues raise URLError instead of hitting a socket.
        print("delete_lead: a raw URLError is converted to RuntimeError, never left to propagate")
        real_delete_client = CleanupClient(api_key="fixture", dry_run=False)
        orig_urlopen = urllib.request.urlopen

        def _raise_url_error(*_a, **_k):
            raise urllib.error.URLError("timed out")

        urllib.request.urlopen = _raise_url_error
        try:
            caught_runtime_error = False
            try:
                real_delete_client.delete_lead("some-lead-id")
            except RuntimeError:
                caught_runtime_error = True
        finally:
            urllib.request.urlopen = orig_urlopen
        _check("a socket timeout (URLError) becomes a RuntimeError delete_lead's caller can catch",
               caught_runtime_error, failures)

        # ---- colliding slugs: --delete must read the manifest's disambiguated
        # filename, never recompute one with a fresh slugify (finding: two
        # campaigns named alike would otherwise re-delete the same ids twice,
        # or silently refuse one of them forever)
        print("delete: colliding export names resolve via the manifest")
        coll_targets = [
            {"id": "aaaaaaaa1111", "name": "Solar list", "status": STATUS_COMPLETED},
            {"id": "bbbbbbbb2222", "name": "Solar list", "status": STATUS_COMPLETED},
        ]
        coll_analytics = {"aaaaaaaa1111": {"leads_count": 1}, "bbbbbbbb2222": {"leads_count": 1}}
        coll_export_client = _FakePagesClient({
            "aaaaaaaa1111": [[{"id": "ca1"}]], "bbbbbbbb2222": [[{"id": "cb1"}]],
        })
        coll_export_ledger = Ledger("instantly_leads_cleanup_selftest_collision_export",
                                     vocabulary=VOCABULARY)
        run_export(coll_export_ledger, coll_export_client, coll_targets, coll_analytics,
                   apply=True, out_dir=out_dir)
        coll_manifest = _load_manifest(out_dir)
        _check("colliding export: first campaign keeps the plain slug",
               coll_manifest["aaaaaaaa1111"]["filename"] == "solar-list.csv", failures)
        _check("colliding export: second campaign's filename carries its own id",
               coll_manifest["bbbbbbbb2222"]["filename"] == "solar-list-bbbbbbbb.csv", failures)

        coll_delete_client = _FakePagesClient({"aaaaaaaa1111": [[]], "bbbbbbbb2222": [[]]})
        coll_delete_ledger = Ledger("instantly_leads_cleanup_selftest_collision_delete",
                                     vocabulary=VOCABULARY)
        coll_results = run_delete(coll_delete_ledger, coll_delete_client, coll_targets,
                                   coll_analytics, set(), out_dir / "report_coll.json",
                                   {"stages": []}, out_dir=out_dir, checkpoint_every=500)
        coll_by_id = {r["id"]: r for r in coll_results}
        _check("colliding campaigns: each --delete reads its OWN exported id, never the other's",
               set(coll_delete_client.delete_calls) == {"ca1", "cb1"}, failures)
        _check("colliding campaigns: no LedgerError from a re-sent id, both delete cleanly",
               (coll_by_id["aaaaaaaa1111"]["delete_status"], coll_by_id["aaaaaaaa1111"]["deletes_done"],
                coll_by_id["bbbbbbbb2222"]["delete_status"], coll_by_id["bbbbbbbb2222"]["deletes_done"])
               == ("deleted", 1, "deleted", 1), failures)
        _check("colliding campaigns: delete_campaigns and per-lead stages both balance",
               coll_delete_ledger.balanced(), failures)

    # ---- default run (no --delete) never calls run_delete at all ----
    print("default run (no --delete)")
    # sys.modules[__name__] — never a fresh `import tools.ingest....` — so this
    # is guaranteed to be the exact module object `main()` below runs against,
    # whether this file was loaded as `__main__` (via `-m`) or as a package.
    _self_module = sys.modules[__name__]
    with tempfile.TemporaryDirectory() as tmp_main:
        # RUNS_DIR must stay under REPO_ROOT — main()'s report line does
        # run_path.relative_to(REPO_ROOT), unguarded (unlike EXPORT_DIR's
        # path stringifier). A scratch subdir of the real runs/ dir, deleted
        # again below, is the one place this fixture is allowed to write.
        scratch_runs = RUNS_DIR / "_selftest_scratch"
        fake_campaigns = [
            {"id": "solar-1", "name": "Solar Company list", "status": STATUS_COMPLETED},
        ]
        fake_analytics = [{"campaign_id": "solar-1", "leads_count": 0}]

        delete_calls: list = []
        orig_run_delete = _self_module.run_delete
        # WP10: main() now reads campaigns_raw(), not campaigns() — patch the
        # method it actually calls, or this would fall through to the real
        # (network) InstantlyProvider.campaigns_raw() despite the fixture key.
        orig_campaigns = CleanupClient.campaigns_raw
        orig_analytics = CleanupClient.campaign_analytics
        orig_export_dir = _self_module.EXPORT_DIR
        orig_runs_dir = _self_module.RUNS_DIR
        orig_pm_ids = _self_module._pm_campaign_ids
        orig_environ = os.environ.get("INSTANTLY_API_KEY")
        try:
            _self_module.run_delete = lambda *a, **k: delete_calls.append((a, k))
            CleanupClient.campaigns_raw = lambda self: fake_campaigns
            CleanupClient.campaign_analytics = lambda self: fake_analytics
            _self_module.EXPORT_DIR = Path(tmp_main) / "exports"
            _self_module.RUNS_DIR = scratch_runs
            _self_module._pm_campaign_ids = lambda: set()
            os.environ["INSTANTLY_API_KEY"] = "fixture-key-no-network"
            exit_code = _self_module.main([])  # dry run: no --apply, no --delete
        finally:
            _self_module.run_delete = orig_run_delete
            CleanupClient.campaigns_raw = orig_campaigns
            CleanupClient.campaign_analytics = orig_analytics
            _self_module.EXPORT_DIR = orig_export_dir
            _self_module.RUNS_DIR = orig_runs_dir
            _self_module._pm_campaign_ids = orig_pm_ids
            if orig_environ is None:
                os.environ.pop("INSTANTLY_API_KEY", None)
            else:
                os.environ["INSTANTLY_API_KEY"] = orig_environ
            if scratch_runs.exists():
                for f in scratch_runs.iterdir():
                    f.unlink()
                scratch_runs.rmdir()
        _check("default (no --delete) run exits clean", exit_code == 0, failures)
        _check("default (no --delete) run: run_delete is called zero times",
               delete_calls == [], failures)

    print(f"\n{len(failures)} failing check(s)" if failures else "\nall checks passed")
    return not failures


def _raises_ledger_error(fn) -> bool:
    try:
        fn()
    except LedgerError:
        return True
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write the CSVs")
    parser.add_argument("--delete", action="store_true",
                         help="delete exported leads from Instantly (never run in WP6a)")
    parser.add_argument("--selftest", action="store_true", help="fixtures only, no network")
    parser.add_argument("--keep", action="append", default=[], metavar="CAMPAIGN_NAME",
                        help="with --delete: refuse this campaign by exact name "
                             "(repeatable); lands as delete:kept_by_name")
    args = parser.parse_args(argv)

    if args.selftest:
        return 0 if run_selftest() else 1

    api_key = os.environ.get("INSTANTLY_API_KEY")
    if not api_key:
        print("INSTANTLY_API_KEY not set — secrets come from the environment only",
              file=sys.stderr)
        return 1

    try:
        pm_ids = _pm_campaign_ids()
    except ImportError as e:
        print(f"cannot select without unit A's PM_CAMPAIGNS: {e}", file=sys.stderr)
        return 1

    started = datetime.now(timezone.utc).isoformat()
    client = CleanupClient(api_key=api_key, dry_run=not (args.apply or args.delete))
    ledger = Ledger("instantly_leads_cleanup", vocabulary=VOCABULARY)

    # RAW read: run_select/run_export below index these dicts by key
    # (id, name, status) — the vendor shape, not the normalised Campaign.
    campaigns = client.campaigns_raw()
    analytics = client.campaign_analytics()
    analytics_by_id = {a.get("campaign_id"): a for a in analytics}
    campaign_leads_total = sum((a.get("leads_count") or 0) for a in analytics)

    targets = run_select(ledger, campaigns, pm_ids)

    if len(targets) != EXPECTED_TARGET_COUNT:
        print(f"NOTE: expected {EXPECTED_TARGET_COUNT} export targets, got "
              f"{len(targets)} — selection rule unchanged, only the workspace "
              f"shifted; check before trusting the count.", file=sys.stderr)
    target_leads = sum((analytics_by_id.get(c.get('id')) or {}).get('leads_count', 0)
                        for c in targets)
    if target_leads != EXPECTED_TARGET_LEADS:
        print(f"NOTE: expected {EXPECTED_TARGET_LEADS} target leads, got "
              f"{target_leads} — same caveat.", file=sys.stderr)

    export_results = run_export(
        ledger, client, targets, analytics_by_id, apply=args.apply, out_dir=EXPORT_DIR)

    report = {
        "tool": "instantly_leads_cleanup",
        "run_id": f"{date.today().isoformat()}-instantly-leads-cleanup",
        "started": started,
        "ended": None,
        "mode": "delete" if args.delete else ("apply" if args.apply else "dry_run"),
        "workspace_before": {
            "campaign_leads_total": campaign_leads_total,
            "note": "campaign-held leads only; no workspace lead-count endpoint "
                    "(GET /workspaces/current has none, /leads/count 400s); ~53 "
                    "lead lists hold an unknown extra on top of this (the 18,712 "
                    "figure in 06-instantly-dispatch.md implies roughly 595)",
        },
        "campaigns": export_results,
        "stages": ledger.to_dict(),
        "balanced": ledger.balanced(),
    }

    _print_table(campaign_leads_total, export_results)

    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    run_path = RUNS_DIR / f"{date.today().isoformat()}-instantly-leads-cleanup.json"

    if args.delete:
        delete_results = run_delete(ledger, client, targets, analytics_by_id, pm_ids,
                                     run_path, report, out_dir=EXPORT_DIR,
                                     keep_names=frozenset(args.keep))
        delete_by_id = {r["id"]: r for r in delete_results}
        for campaign_entry in report["campaigns"]:
            d = delete_by_id.get(campaign_entry["id"])
            if d:
                campaign_entry["delete"] = {
                    "status": d["delete_status"], "reason": d["reason"],
                    "deletes_done": d["deletes_done"], "leads_total": d["leads_total"],
                }
        report["stages"] = ledger.to_dict()
        report["balanced"] = ledger.balanced()

    report["ended"] = datetime.now(timezone.utc).isoformat()
    run_path.write_text(json.dumps(report, indent=2))
    print(f"run report: {run_path.relative_to(REPO_ROOT)}")

    if not report["balanced"]:
        print("LEDGER DID NOT BALANCE", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
