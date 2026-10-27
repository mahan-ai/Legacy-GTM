"""
Lead magnets: the Outreach Copy context the reply agent needs to answer a
magnet-campaign lead (RA-1, F16). Pure plumbing, stdlib only, no network of
its own: callers hand it a store (`chase.AwsCliStore` locally, `S3Store` in
the Lambda) and the raw records (or a dev fixture lead) they already read.

- `load(store, key)`: the latest exported YAML, parsed with
  `outreach_copy.loads` (never `outreach_copy.load`, which reads the local
  git file: the Lambda has no git checkout). Cached `CACHE_TTL_S` seconds per
  (store, key), so a sheet export shows up within 5 minutes with no redeploy
  (F16.1). On a failed refresh it falls back to the last good copy, with
  `stale: <why>`; with no earlier copy at all it returns `(None, <why>)`.
- `ref_from_records` / `ref_from_fixture`: which hook and magnet a lead got,
  from RAW records (never `flatten_record`, which caps a value at 1500 chars
  and can cut a long `send_vars` JSON string in half). The enrollment's own
  fields win; `send_vars` only counts when its `_campaign` still names the
  campaign the lead is in now (a stale `send_vars` from an earlier campaign
  must never be read as this one's).
- `block(...)`: the prompt section the reply agent adds to a magnet lead's
  context, asset tokens (`[asset N]`) already replaced with the asset's name
  and link, so the bare token never reaches the model (F16.11).
- `MAGNET_EXTRA`: the extra prompt rules for a magnet thread (clean yes,
  yes-plus-question, the promised-by rule).
- `links(...)`: the sales calendar plus the follow-up asset links the
  magnet's Reply context names, for the reply agent's link whitelist.

No timing rule lives here: `times_from` is read off the thread record and
the Reply context text by the reply agent (RA-2); this module only carries
the prompt text through.

    python3 -m tools.ingest.magnet_context --check --env dev|prod
    python3 -m tools.ingest.magnet_context --selftest
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time

DEFAULT_KEY = "outreach-copy/latest.yaml"
CACHE_TTL_S = 300

# (store bucket, key) -> (fetched_at, cfg). One process-wide cache: the
# Lambda keeps it warm between invocations on the same container. Keyed by
# `store.bucket` (both `AwsCliStore` and `S3Store` carry one), never
# `id(store)` — the Lambda builds a fresh store every invocation
# (reply_handler._handle, CrashGuard), so an identity-keyed cache missed on
# every call (or hit by luck when a freed id was reused) and the 5-minute
# TTL, and the stale-fallback path, never actually ran across invocations.
# A store with no `.bucket` (a test double) falls back to its identity so it
# still caches within one process, just not across a fresh instance of it.
_CACHE: dict[tuple, tuple[float, object]] = {}


def _cache_key(store, key: str) -> tuple:
    bucket = getattr(store, "bucket", None)
    return (bucket, key) if bucket is not None else (id(store), key)

_ASSET_TOKEN = re.compile(r"(?i)\[asset\s+(\d+)\]")


# ──────────────────────────────────────────────────────────── load + cache

def load(store, key: str = DEFAULT_KEY, *, now: float | None = None, loader=None) -> tuple[object | None, str | None]:
    """`(cfg, None)` on a fresh read or a cache hit inside `CACHE_TTL_S`
    seconds; on a failed refresh, the last good `cfg` with `stale: <why>`
    when one exists, else `(None, <why>)`. `loader(text) -> cfg` defaults to
    `outreach_copy.loads`, imported lazily (W1 builds that module; a test
    passes its own `loader` and never needs it to exist)."""
    now = time.time() if now is None else now
    cache_key = _cache_key(store, key)
    cached = _CACHE.get(cache_key)
    if cached is not None and now - cached[0] < CACHE_TTL_S:
        return cached[1], None
    why = None
    cfg = None
    try:
        text = store.get_text(key)
    except Exception as e:  # noqa: BLE001 - any store failure is "can't refresh"
        why = f"{type(e).__name__}: {e}"
    else:
        if text is None:
            why = "missing key"
        else:
            parse = loader
            if parse is None:
                from .outreach_copy import loads as parse  # lazy: W1's module
            try:
                cfg = parse(text)
            except Exception as e:  # noqa: BLE001 - an unparseable export
                why = f"{type(e).__name__}: {e}"
    if why is None:
        _CACHE[cache_key] = (now, cfg)
        return cfg, None
    if cached is not None:
        return cached[1], f"stale: {why}"
    return None, why


# ──────────────────────────────────────────────────────────────── the ref

def _raw_text(record: dict | None, slug: str) -> str:
    """The first entry's raw text value for a text attribute of an Attio
    record (`{"values": {slug: [{"value": "..."}]}}`), uncapped: never
    through `reply_agent.flatten_record`, which caps a value at 1500 chars
    and can cut a long `send_vars` JSON string in half."""
    entries = ((record or {}).get("values") or {}).get(slug) or []
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get("value"), str) and entry["value"].strip():
            return entry["value"]
    return ""


def ref_from_records(person_raw: dict | None, enrollment_raw: dict | None,
                     campaign_name: str) -> dict | None:
    """The lead's `{hook_id, magnet_id, config_version, source}`: the
    enrollment's own fields first (create-only, so never stale), else the
    person's `send_vars`, and only when its `_campaign` still names this
    campaign (a referral or an old campaign's send_vars never counts).
    `None` when neither resolves."""
    hook_id = _raw_text(enrollment_raw, "hook_id")
    magnet_id = _raw_text(enrollment_raw, "magnet_id")
    if hook_id and magnet_id:
        return {"hook_id": hook_id, "magnet_id": magnet_id,
                "config_version": _raw_text(enrollment_raw, "config_version"), "source": "enrollment"}
    raw_send_vars = _raw_text(person_raw, "send_vars")
    if raw_send_vars:
        try:
            send_vars = json.loads(raw_send_vars)
        except ValueError:
            send_vars = None
        if isinstance(send_vars, dict) and str(send_vars.get("_campaign") or "") == str(campaign_name or ""):
            hook_id, magnet_id = send_vars.get("_hook_id"), send_vars.get("_magnet_id")
            if hook_id and magnet_id:
                return {"hook_id": str(hook_id), "magnet_id": str(magnet_id),
                        "config_version": str(send_vars.get("_config_version") or ""), "source": "send_vars"}
    return None


def ref_from_fixture(lead: dict | None, campaign_name: str) -> dict | None:
    """The same resolution as `ref_from_records`, for a dev fixture lead
    (plain JSON: `lead["enrollment"]`, `lead["send_vars"]`, never Attio's
    raw `values` shape)."""
    lead = lead or {}
    enr = lead.get("enrollment") or {}
    hook_id, magnet_id = enr.get("hook_id"), enr.get("magnet_id")
    if hook_id and magnet_id:
        return {"hook_id": str(hook_id), "magnet_id": str(magnet_id),
                "config_version": str(enr.get("config_version") or ""), "source": "enrollment"}
    send_vars = lead.get("send_vars")
    if isinstance(send_vars, dict) and str(send_vars.get("_campaign") or "") == str(campaign_name or ""):
        hook_id, magnet_id = send_vars.get("_hook_id"), send_vars.get("_magnet_id")
        if hook_id and magnet_id:
            return {"hook_id": str(hook_id), "magnet_id": str(magnet_id),
                    "config_version": str(send_vars.get("_config_version") or ""), "source": "send_vars"}
    return None


# ──────────────────────────────────────────────────────────── the prompt

MAGNET_EXTRA = """
The LEAD MAGNET CAMPAIGN section above replaces the playbook's "What we asked": lead with it, not a re-pitch of the first email.
- Offer the pilot or a tour video only where the Reply context above says to; otherwise never mention either.
- magnet_yes: true the moment they accept the magnet (even if they also ask a question); false otherwise.
- magnet_promised_by: the latest date you told them to expect it, if any; it must fall on or before the stated "Deliver by" date above, else leave it null.
- times_from: the earliest day a call may be offered, read from the Reply context above if it names one, else today; "YYYY-MM-DD", never a reasoning step.
- A clean yes (no question, no doubt, no new ask): intent yes, auto_send_ok true, magnet_yes true, 1 to 2 lines only (thanks, that you're on it, roughly when it lands), then offer a short call with times (offer_times true). Never write a link, a date or a time yourself and never say "attached": code adds the one link allowed and the times.
- A yes plus a question, or any doubt: intent question, auto_send_ok false, magnet_yes true (the magnet is still registered; a human still answers).
""".strip()


def _fill_asset_tokens(text: str, assets: dict | None) -> str:
    """Every `[asset N]` in `text` replaced with `<name> (<link>)` (or just
    `<name>` with no link); an id `assets` doesn't carry is dropped rather
    than left as a bare token, so `[asset N]` never reaches the model."""
    def sub(match: re.Match) -> str:
        asset = (assets or {}).get(match.group(1))
        if asset is None:
            return ""
        name = getattr(asset, "name", "") or f"asset {match.group(1)}"
        link = getattr(asset, "link", "") or ""
        return f"{name} ({link})" if link else name
    return _ASSET_TOKEN.sub(sub, text or "")


def block(ref: dict, magnet, hook, *, level: str, deliver_by: str | None, status_line: str,
         assets: dict | None, today: str | None = None) -> str:
    """The LEAD MAGNET CAMPAIGN prompt section. `magnet`/`hook` are
    `outreach_copy.Magnet`/`Hook` (or anything with the same attributes);
    `assets` is the Outreach Copy asset map (id -> `outreach_copy.Asset`).
    `today` (contract §3.14: "today's date and the deliver-by date
    included") defaults to the real UTC date; a caller passes it explicitly
    for a reproducible block. `build_messages` also puts its own "Today:"
    line in the prompt (reply_agent.py), so this is belt-and-suspenders,
    not the only place the model sees the date."""
    if today is None:
        import datetime
        today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    reply_context = _fill_asset_tokens(getattr(magnet, "reply_context", "") or "", assets)
    asset_lines = []
    for asset_id in getattr(magnet, "assets", ()) or ():
        asset = (assets or {}).get(asset_id)
        if asset is not None:
            asset_lines.append(f"{asset.id} · {asset.name} · {asset.when} · {asset.link}")
    lines = [
        f"LEAD MAGNET CAMPAIGN (Outreach Copy, config {ref.get('config_version') or '?'}).",
        f"Hook {hook.id} · {hook.name}: why we wrote to them. "
        f"Reply notes: {getattr(hook, 'reply_notes', '') or '(none)'}",
        f"Lead magnet {magnet.id} · {magnet.name}: what email 1 offered for a yes. "
        f"What they get: {getattr(magnet, 'what_they_get', '') or '(none)'}",
        f"Reply context: {reply_context or '(empty: draft only)'}",
        "Follow-up assets you may offer when their reply matches: "
        + ("; ".join(asset_lines) if asset_lines else "(none)"),
        f"Their level: {level}. Magnet status: {status_line}. Today: {today}. "
        f"Deliver by, if they say yes now: {deliver_by or '(not set)'}.",
    ]
    return "\n".join(lines)


def _sales_calendar_link() -> str:
    """`calendars.sales` from the repo's `assets.json`, read directly (never
    through `reply_agent`, which this module must not import: `reply_agent`
    imports `magnet_context` lazily inside its own magnet path, and an
    import back the other way would be a cycle)."""
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (os.environ.get("REPLY_CONTEXT_DIR"),
                os.path.join(os.path.dirname(here), "reply_context"),
                os.path.join(here, "..", "..", "context", "reply-agent")):
        if not base:
            continue
        try:
            with open(os.path.join(base, "assets.json")) as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        link = ((data.get("calendars") or {}).get("sales") or {}).get("link")
        if link:
            return link
    return ""


def links(magnet, hook, assets: dict | None) -> list[tuple[str, str]]:
    """Exactly the sales calendar, plus the Link of every follow-up asset
    the magnet's Reply context names, in that order, no repeats. `hook` is
    unused today (kept so a future hook-specific link has somewhere to go
    without changing the call sites)."""
    del hook
    out: list[tuple[str, str]] = []
    sales = _sales_calendar_link()
    if sales:
        out.append(("sales calendar", sales))
    seen = {url for _, url in out}
    for asset_id in getattr(magnet, "assets", ()) or ():
        asset = (assets or {}).get(asset_id)
        link = getattr(asset, "link", "") if asset is not None else ""
        if link and link not in seen:
            out.append((asset.name, link))
            seen.add(link)
    return out


# ──────────────────────────────────────────────────────────────── CLI

def _bucket_and_prefix(env_name: str) -> tuple[str, str]:
    from . import chase as chase_mod
    bucket = os.environ.get("INGEST_BUCKET") or chase_mod.DEFAULT_BUCKET
    return bucket, ("dev/" if env_name == "dev" else "prod/")


def cmd_check(env_name: str) -> int:
    from . import chase as chase_mod
    bucket, prefix = _bucket_and_prefix(env_name)
    store = chase_mod.AwsCliStore(bucket)
    cfg, err = load(store, prefix + DEFAULT_KEY)
    if cfg is None:
        print(f"ERROR: {err}")
        return 1
    hooks = getattr(cfg, "hooks", {}) or {}
    magnets = getattr(cfg, "magnets", {}) or {}
    print(f"config {cfg.version} · hooks {len(hooks)} · magnets {len(magnets)}")
    if err:
        print(f"  ({err})")
    bad = 0
    for magnet in magnets.values():
        if getattr(magnet, "approach", "") == "sales" and getattr(magnet, "status", "") == "live":
            n = len(getattr(magnet, "reply_context", "") or "")
            print(f"  magnet {magnet.id}: reply context {n} chars")
            if n == 0:
                bad += 1
    return 1 if bad else 0


# ──────────────────────────────────────────────────────────── selftest

def _check(label: str, cond: bool, failures: list[str]) -> None:
    print(f"  {'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        failures.append(label)


class _FakeStore:
    """`get_text(key)` answers fed in order; an `Exception` instance raises."""

    def __init__(self, answers: dict[str, list]) -> None:
        self.answers = {k: list(v) for k, v in answers.items()}
        self.calls: list[str] = []

    def get_text(self, key: str) -> str | None:
        self.calls.append(key)
        answer = self.answers[key].pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def selftest() -> list[str]:
    failures: list[str] = []

    class Cfg:
        def __init__(self, version: str) -> None:
            self.version = version
            self.hooks: dict = {}
            self.magnets: dict = {}

    loader = lambda text: Cfg(text)  # noqa: E731 - "build a config object directly" (CONTEXT.md)

    print("magnet_context: load + cache")
    store = _FakeStore({"k": ["v1", "v2"]})
    cfg1, err1 = load(store, "k", now=0, loader=loader)
    cfg2, err2 = load(store, "k", now=100, loader=loader)
    _check("a read inside CACHE_TTL_S is cached (one store call, same object)",
           err1 is None and err2 is None and cfg1 is cfg2 and store.calls == ["k"], failures)
    cfg3, err3 = load(store, "k", now=0 + CACHE_TTL_S, loader=loader)
    _check("the cache expires at CACHE_TTL_S and refreshes",
           err3 is None and cfg3.version == "v2" and store.calls == ["k", "k"], failures)

    print("magnet_context: the cache is keyed by bucket, not store identity "
          "(reply_handler builds a fresh store every Lambda invocation)")
    store_a = _FakeStore({"k2": ["v1"]})
    store_a.bucket = "gtm-hub-ingest-123"
    store_b = _FakeStore({"k2": ["v2-should-never-be-read"]})
    store_b.bucket = "gtm-hub-ingest-123"  # same bucket, a fresh object (new Lambda invocation)
    cfg_a, err_a = load(store_a, "k2", now=0, loader=loader)
    cfg_b, err_b = load(store_b, "k2", now=1, loader=loader)
    _check("a second store with the same .bucket hits the first's cache entry, no new read",
           err_a is None and err_b is None and cfg_a is cfg_b and cfg_b.version == "v1"
           and store_b.calls == [], failures)
    store_c = _FakeStore({"k2": ["v3"]})
    store_c.bucket = "a-different-bucket"
    cfg_c, err_c = load(store_c, "k2", now=1, loader=loader)
    _check("a different .bucket is a distinct cache entry",
           err_c is None and cfg_c.version == "v3" and store_c.calls == ["k2"], failures)

    print("magnet_context: a failed refresh falls back to the stale copy")
    store2 = _FakeStore({"k": ["v1", RuntimeError("s3 read failed")]})
    good, _ = load(store2, "k", now=0, loader=loader)
    stale, why = load(store2, "k", now=10_000, loader=loader)
    _check("the last good config comes back, with a stale: error",
           stale is good and stale.version == "v1" and why == "stale: RuntimeError: s3 read failed", failures)

    print("magnet_context: no earlier copy at all")
    store3 = _FakeStore({"k": [None]})
    none_cfg, none_why = load(store3, "k", now=0, loader=loader)
    _check("a missing key with nothing cached yet: (None, <why>), no 'stale:' prefix",
           none_cfg is None and none_why == "missing key", failures)
    store4 = _FakeStore({"k": ["not: [valid, yaml"]})
    bad_loader = lambda text: (_ for _ in ()).throw(ValueError("bad config"))  # noqa: E731
    bad_cfg, bad_why = load(store4, "k", now=0, loader=bad_loader)
    _check("an unparseable export with nothing cached: (None, <why>)",
           bad_cfg is None and bad_why == "ValueError: bad config", failures)

    print("magnet_context: ref_from_records (enrollment wins, send_vars only for this campaign)")
    enr = {"values": {"hook_id": [{"value": "H1"}], "magnet_id": [{"value": "24"}],
                      "config_version": [{"value": "oc-abc123"}]}}
    _check("the enrollment's own fields",
           ref_from_records({}, enr, "sales/Leasing/L4/C-suite/11-250/magnet")
           == {"hook_id": "H1", "magnet_id": "24", "config_version": "oc-abc123", "source": "enrollment"},
           failures)
    sv = json.dumps({"_campaign": "sales/Leasing/L2/Manager/11-250/magnet", "_hook_id": "H91",
                     "_magnet_id": "90", "_config_version": "oc-xyz789"})
    person = {"values": {"send_vars": [{"value": sv}]}}
    _check("no enrollment: send_vars, only when _campaign matches this campaign",
           ref_from_records(person, None, "sales/Leasing/L2/Manager/11-250/magnet")
           == {"hook_id": "H91", "magnet_id": "90", "config_version": "oc-xyz789", "source": "send_vars"}
           and ref_from_records(person, None, "sales/Leasing/L1/Agent/11-250/magnet") is None
           and ref_from_records({}, {}, "x") is None, failures)
    long_payload = {"_campaign": "sales/Leasing/L3/Head/11-250/magnet", "_hook_id": "H90", "_magnet_id": "91",
                    "_config_version": "oc-longlonglong", "subject_1": "x" * 2400, "email_1": "y" * 2400}
    long_sv = json.dumps(long_payload)
    _check("a 2,400-char send_vars (over flatten_record's 1500-char cap) resolves from the raw record",
           len(long_sv) > 1500
           and ref_from_records({"values": {"send_vars": [{"value": long_sv}]}}, None,
                                "sales/Leasing/L3/Head/11-250/magnet")
           == {"hook_id": "H90", "magnet_id": "91", "config_version": "oc-longlonglong", "source": "send_vars"},
           failures)

    print("magnet_context: ref_from_fixture (same order, plain JSON)")
    _check("a dev fixture lead: enrollment first, send_vars when the campaign matches",
           ref_from_fixture({"enrollment": {"hook_id": "H90", "magnet_id": "91"}}, "x")
           == {"hook_id": "H90", "magnet_id": "91", "config_version": "", "source": "enrollment"}
           and ref_from_fixture({"send_vars": {"_campaign": "c", "_hook_id": "H91", "_magnet_id": "90",
                                              "_config_version": "oc-1"}}, "c")
           == {"hook_id": "H91", "magnet_id": "90", "config_version": "oc-1", "source": "send_vars"}
           and ref_from_fixture({"send_vars": {"_campaign": "other", "_hook_id": "H91", "_magnet_id": "90"}}, "c")
           is None and ref_from_fixture(None, "c") is None, failures)

    print("magnet_context: block (asset tokens replaced, never a bare token)")
    from types import SimpleNamespace
    hook = SimpleNamespace(id="H1", name="Slow listing", reply_notes="If they say it's not their listing, apologize.")
    asset90 = SimpleNamespace(id="90", name="TEST · Demo walkthrough", when="once they ask what it looks like",
                              link="https://naironai.com/demo")
    magnet = SimpleNamespace(id="91", name="TEST · Custom after-hours check",
                             what_they_get="a custom after-hours check, delivered as a link",
                             reply_context="Say it is on its way. If they want to see what it looks like, "
                                          "point them to [asset 90] (https://naironai.com/demo). Offer call "
                                          "times from the deliver-by date on.",
                             assets=("90",))
    assets = {"90": asset90}
    text = block({"config_version": "oc-abc123"}, magnet, hook, level="L2", deliver_by="2026-10-31",
                status_line="needed", assets=assets, today="2026-10-27")
    _check("the block names the hook and magnet, fills [asset 90], and never leaks a bare token",
           "LEAD MAGNET CAMPAIGN (Outreach Copy, config oc-abc123)." in text
           and "Hook H1 · Slow listing" in text and "Lead magnet 91 · TEST" in text
           and "TEST · Demo walkthrough (https://naironai.com/demo)" in text
           and "[asset" not in text and "90 · TEST · Demo walkthrough" in text
           and "Deliver by, if they say yes now: 2026-10-31." in text and "Their level: L2." in text, failures)
    _check("today's date is included (contract §3.14), passed explicitly or defaulted",
           "Today: 2026-10-27." in text
           and re.search(r"Today: \d{4}-\d{2}-\d{2}\.", block(
               {"config_version": "v"}, magnet, hook, level="L2", deliver_by=None,
               status_line="needed", assets=assets)) is not None, failures)
    empty_magnet = SimpleNamespace(id="90", name="TEST · Walkthrough link", what_they_get="",
                                   reply_context="", assets=())
    text_empty = block({"config_version": "oc-abc123"}, empty_magnet, hook, level="L4", deliver_by=None,
                       status_line="needed", assets={}, today="2026-10-27")
    _check("an empty reply context and no deliver_by read as '(empty...)' / '(not set)', never crash",
           "(empty: draft only)" in text_empty and "(not set)" in text_empty
           and "Follow-up assets you may offer when their reply matches: (none)" in text_empty, failures)
    _check("an asset id not in the map is dropped, never left as a bare [asset N]",
           "[asset" not in block({"config_version": "v"}, SimpleNamespace(
               id="91", name="m", what_they_get="", reply_context="See [asset 404].", assets=("404",)), hook,
               level="L1", deliver_by=None, status_line="needed", assets={}, today="2026-10-27"), failures)

    print("magnet_context: links (the sales calendar, then named asset links, no repeats)")
    found = links(magnet, hook, assets)
    _check("the sales calendar first, then asset 90's link",
           found and found[0][1].startswith("https://cal.com/") and found[-1] == ("TEST · Demo walkthrough",
                                                                                   "https://naironai.com/demo"),
           failures)
    _check("an asset the Reply context never names is left out",
           links(SimpleNamespace(assets=()), hook, assets) == found[:1], failures)

    print(f"\n{len(failures)} failing check(s)" if failures else "\nall magnet_context checks passed")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="read the live config (read-only)")
    parser.add_argument("--env", choices=("dev", "prod"), default="prod")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return 0 if not selftest() else 1
    if args.check:
        return cmd_check(args.env)
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
