"""
tools/ingest/linkedin_find.py — the LinkedIn-URL button (Luka, 2026-10-22).

Same shape as `phone_find.py`: an Attio Record action workflow's HTTP
Request block POSTs {record_id, email} to `/linkedin/find`, which calls
`find_and_write` below. Built because the phone waterfall's `parvenu` step
needs a `linkedin.com/in/<vanity-slug>` URL and a chunk of banked people
(Brittany Pokorzynski, 2026-10-22) have none on file — this backfills it
from the one thing every banked person already has: their email.

Two-step waterfall, both through treg's routed `people.identity.resolve`
(reverse email → LinkedIn), pinned in order with `X-Treg-Route-Prefer` +
`X-Treg-Route-Waterfall: 0`, same technique `phone_find.py` uses and for
the same reason — a stable `output.linkedin_url` shape regardless of which
child answers, and OUR chosen cost order rather than treg's own:

    1. Findymail   ~$0.0198/found  31.8% hit rate, best-reviewed of the two
    2. Fiber AI    ~$0.04/found    33.8% hit rate

A name+company-only waterfall step (LeadsForge, for people with no usable
email) was researched and deliberately left out of this first version: it's
an async bulk-submission API, not a synchronous single-call like these two,
and every person this button runs on already has an email (they're on an
Attio record with one) — so it isn't needed yet. Add it as step 3 if emails
alone turn out to miss too often.

Writes, on a hit:
  - `linkedin` — the existing text attribute `find`/`parvenu` already read.
  - `linkedin_source` — the same provenance-not-confirmation note as
    `phone_source`: a reverse-email match can land on the wrong person with
    a common name, so this is never written as verified.

A miss writes nothing and returns `{"found": False}`.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field

from .attio import Attio

_STEP_CEILING_USD = 1.0


def _finder_modules():
    """Same fallback as `phone_find._finder_modules`: `tools.finder`
    locally, the top-level `finder` package beside `ingest` in the deploy
    zip."""
    try:
        from ..finder.treg import TregClient
    except (ImportError, ValueError):
        from finder.treg import TregClient  # type: ignore[no-redef]
    return TregClient


@dataclass
class LinkedinFindResult:
    found: bool
    linkedin_url: str | None = None
    provider: str | None = None
    cost_usd: float = 0.0
    steps: list[dict] = field(default_factory=list)
    write: dict | None = None
    error: str | None = None


def _step_log(step: str, found: bool, cost_usd: float = 0.0, detail: str = "") -> dict:
    return {"step": step, "found": found, "cost_usd": round(cost_usd, 4), "detail": detail[:200]}


def _treg_routed_linkedin(treg, *, prefer: str, email: str, tag: str) -> tuple[str | None, float, str]:
    resp = treg.call(
        "treg.people.identity.resolve", method="POST", body={"email": email}, tag=tag,
        max_cost_usd=_STEP_CEILING_USD,
        headers={"X-Treg-Route-Prefer": prefer, "X-Treg-Route-Waterfall": "0"},
    )
    if not resp.ok or not isinstance(resp.body, dict):
        return None, resp.cost_usd, f"treg {prefer}: {resp.status} {resp.text[:150]}"
    url = (resp.body.get("output") or {}).get("linkedin_url")
    served_by = (resp.body.get("_treg") or {}).get("served_by")
    if url:
        return url, resp.cost_usd, f"found via {served_by or prefer}"
    return None, resp.cost_usd, "miss"


def find_and_write(
    *, record_id: str, email: str | None, attio: Attio, treg=None,
) -> LinkedinFindResult:
    """Run the waterfall for one person, write the first hit. Never raises
    for a step that simply missed — only refused outright when there's no
    email to work with (treg's routed identity resolver is email-only
    here; see the module docstring for why name+company is out of scope
    for now)."""
    if not email:
        return LinkedinFindResult(found=False, error="need email")

    TregClient = _finder_modules()
    treg = treg or TregClient.from_env(max_cost_usd=_STEP_CEILING_USD)
    if treg is None:
        return LinkedinFindResult(found=False, error="TREG_TOKEN not set")

    result = LinkedinFindResult(found=False)
    url: str | None = None
    provider = ""
    cost = 0.0

    url, cost, detail = _treg_routed_linkedin(treg, prefer="findymail", email=email, tag="linkedin_find:findymail")
    result.steps.append(_step_log("treg:findymail", bool(url), cost, detail))
    if url:
        provider = "findymail"

    if not url:
        url, cost, detail = _treg_routed_linkedin(treg, prefer="fiber-ai", email=email, tag="linkedin_find:fiber-ai")
        result.steps.append(_step_log("treg:fiber-ai", bool(url), cost, detail))
        if url:
            provider = "fiber-ai"

    if not url:
        return result

    result.found = True
    result.linkedin_url = url
    result.provider = provider
    result.cost_usd = cost

    note = f"{provider}, ${cost:.3f}, {_dt.date.today().isoformat()}, unverified"
    try:
        attio.merge("people", record_id, {"linkedin": url, "linkedin_source": note})
        result.write = {"applied": not attio.dry_run}
    except Exception as e:
        result.write = {"applied": False, "error": str(e)[:300]}
    return result
