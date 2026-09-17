"""
Live comparison: existing path vs Jev, on real data, never fixtures.

Three stations, same sample each time, dimensions the earlier design
asked for (accuracy against stored labels, speed, cost, schema validity,
blanks / abstain, type errors):

  1. title tail — Attio people (job_title + stored seniority/role_type)
     plus real finder roster titles the regex left incomplete
  2. identify    — the 2026-09-15-batch-4-acc packs and the Sonnet
     response already stamped for those ten people
  3. judge       — the write-01 hooks those people actually got, plus
     the Sonnet judge-01 verdicts, plus regex_judge on the same hooks

Nothing here writes to Attio. Jev is optional by construction: no
TYPESAFE_API_KEY and that half records `skipped`, the existing path
still runs. OpenRouter is the same.

    python3 -m tools.ingest.bench_jev
    python3 -m tools.ingest.bench_jev --classify-n 100 --min-n 100 --no-jev
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time

from . import jev, llm
from .attio import Attio, AttioError
from .enrich import ROLE_TYPE, SENIORITY, classify
from .ledger import Ledger
from .report import now_iso, write_report

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_IDENTIFY_RUN = os.path.join(
    REPO, "tools", "research", "runs", "2026-09-15-batch-4-acc")
DEFAULT_FINDER_CSV = os.path.join(
    REPO, "tools", "finder", "runs", "2026-09-15-cohort-people.csv")
FINDER_RUNS_DIR = os.path.join(REPO, "tools", "finder", "runs")
RESEARCH_RUNS_DIR = os.path.join(REPO, "tools", "research", "runs")
MIN_CLASSIFY = 100


def _read_json(path: str):
    with open(path) as f:
        return json.load(f)


def _timed(fn, *args, **kwargs):
    t0 = time.perf_counter()
    out = fn(*args, **kwargs)
    return out, round(time.perf_counter() - t0, 4)


# ---------------------------------------------------------------- classify

def _person_row(record: dict) -> dict | None:
    title = Attio.value(record, "job_title")
    if not title or not str(title).strip():
        return None
    seniority = Attio.value(record, "seniority")
    role = Attio.value(record, "role_type")
    if seniority not in SENIORITY:
        seniority = None
    if role not in ROLE_TYPE:
        role = None
    regex = classify(str(title))
    return {
        "record_id": Attio.record_id(record),
        "job_title": str(title),
        "attio_seniority": seniority,
        "attio_role_type": role,
        "regex_seniority": regex.seniority,
        "regex_role_type": regex.role_type,
        "regex_complete": bool(regex.seniority and regex.role_type),
        "source": "attio",
    }


def sample_attio(attio: Attio, n: int) -> list[dict]:
    """Live people who already have a title. Ground truth is the
    seniority / role_type Attio already stores — the production
    regex-then-model path, not a fixture. Pages until `n` unique titles
    (or the scan cap), so a 100-row bench is not stuck on one 200-record
    page that happened to be regex-heavy."""
    collected: list[dict] = []
    seen: set[str] = set()
    offset = 0
    page_size = 200
    scan_cap = max(n * 5, 500)
    filt = {"$and": [
        {"job_title": {"$not_empty": True}},
        {"seniority": {"$not_empty": True}},
    ]}
    while len(collected) < n * 2 and offset < scan_cap:
        body: dict = {"limit": page_size, "offset": offset, "filter": filt}
        try:
            page = attio._request("POST", "/objects/people/records/query", body)["data"]
        except AttioError:
            page = attio._request(
                "POST", "/objects/people/records/query",
                {"limit": page_size, "offset": offset},
            )["data"]
        if not page:
            break
        for rec in page:
            row = _person_row(rec)
            if not row or row["job_title"] in seen:
                continue
            seen.add(row["job_title"])
            collected.append(row)
        if len(page) < page_size:
            break
        offset += page_size
    tail = [r for r in collected if not r["regex_complete"]]
    head = [r for r in collected if r["regex_complete"]]
    half = max(n // 2, 1)
    sample = tail[:half] + head[: n - len(tail[:half])]
    if len(sample) < n:
        extra = [r for r in collected if r not in sample]
        sample.extend(extra[: n - len(sample)])
    return sample[:n]


def sample_finder(path: str, n: int) -> list[dict]:
    """Real finder roster titles, skipping the catchall/.test fixtures."""
    if not os.path.exists(path):
        return []
    out = []
    seen = set()
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            domain = (row.get("company_domain") or "").lower()
            if domain.endswith(".test") or "catchall" in domain:
                continue
            title = (row.get("job_title") or "").strip()
            if not title or title in seen:
                continue
            seen.add(title)
            regex = classify(title)
            out.append({
                "record_id": f"finder:{row.get('email') or title}",
                "job_title": title,
                "attio_seniority": None,
                "attio_role_type": row.get("role_type") or None,
                "regex_seniority": regex.seniority,
                "regex_role_type": regex.role_type,
                "regex_complete": bool(regex.seniority and regex.role_type),
                "source": "finder",
            })
    tail = [r for r in out if not r["regex_complete"]]
    return (tail + [r for r in out if r["regex_complete"]])[:n]


def sample_finder_dir(directory: str, n: int, *, skip_titles: set[str] | None = None) -> list[dict]:
    """Union of real finder people.csv files under `directory`, same
    catchall/.test skip as `sample_finder`. Used to pad the sample to
    MIN_CLASSIFY when one roster file is short."""
    skip_titles = set(skip_titles or ())
    out: list[dict] = []
    seen: set[str] = set(skip_titles)
    if not os.path.isdir(directory):
        return []
    for name in sorted(os.listdir(directory)):
        if not name.endswith("-people.csv"):
            continue
        path = os.path.join(directory, name)
        for row in sample_finder(path, 10_000):
            if row["job_title"] in seen:
                continue
            seen.add(row["job_title"])
            out.append(row)
            if len(out) >= n:
                return out
    return out[:n]


def _agree(got, want) -> bool | None:
    if want is None or got is None:
        return None
    return got == want


def run_classify(rows: list[dict], *, use_jev: bool, use_openrouter: bool) -> dict:
    # Existing path: regex first, model only on the tail. Sending the
    # regex-complete titles to a model would be paying for an answer the
    # table already has — the thing this pipeline is built not to do.
    tail_titles = [r["job_title"] for r in rows if not r["regex_complete"]]
    existing, existing_s = {}, 0.0
    if use_openrouter and tail_titles:
        existing, existing_s = _timed(llm.classify_titles, tail_titles)
    jev_got, jev_s = {}, 0.0
    jev_skip = None
    if use_jev:
        if jev.available() and tail_titles:
            jev_got, jev_s = _timed(jev.classify_titles, tail_titles)
        elif not jev.available():
            jev_skip = "no_api_key: TYPESAFE_API_KEY not set"

    per = []
    stats = {
        "n": len(rows),
        "regex_complete": 0,
        "tail": 0,
        "openrouter_resolved": 0,
        "jev_resolved": 0,
        "openrouter_seniority_agree": 0,
        "openrouter_role_agree": 0,
        "jev_seniority_agree": 0,
        "jev_role_agree": 0,
        "regex_seniority_agree": 0,
        "regex_role_agree": 0,
        "openrouter_blank": 0,
        "jev_blank": 0,
        "jev_type_error": 0,
        "openrouter_type_error": 0,
        "compared_seniority": 0,
        "compared_role": 0,
        "tail_compared_seniority": 0,
        "tail_compared_role": 0,
        "openrouter_seconds": existing_s,
        "jev_seconds": jev_s,
        "jev_skipped": jev_skip,
    }
    labeled = [r for r in rows if r["attio_seniority"] or r["attio_role_type"]]
    stats["labeled"] = len(labeled)

    for row in rows:
        title = row["job_title"]
        or_c = existing.get(title)
        jv_c = jev_got.get(title)
        if row["regex_complete"]:
            stats["regex_complete"] += 1
        else:
            stats["tail"] += 1
            if or_c and (or_c.seniority or or_c.role_type):
                stats["openrouter_resolved"] += 1
            else:
                stats["openrouter_blank"] += 1
            if jv_c and (jv_c.seniority or jv_c.role_type):
                stats["jev_resolved"] += 1
            else:
                stats["jev_blank"] += 1
            if or_c and or_c.seniority and or_c.seniority not in SENIORITY:
                stats["openrouter_type_error"] += 1
            if or_c and or_c.role_type and or_c.role_type not in ROLE_TYPE:
                stats["openrouter_type_error"] += 1
            if jv_c and jv_c.seniority and jv_c.seniority not in SENIORITY:
                stats["jev_type_error"] += 1
            if jv_c and jv_c.role_type and jv_c.role_type not in ROLE_TYPE:
                stats["jev_type_error"] += 1

        want_s, want_r = row["attio_seniority"], row["attio_role_type"]
        if want_s:
            stats["compared_seniority"] += 1
            if _agree(row["regex_seniority"], want_s):
                stats["regex_seniority_agree"] += 1
            if not row["regex_complete"]:
                stats["tail_compared_seniority"] += 1
                if or_c and _agree(or_c.seniority, want_s):
                    stats["openrouter_seniority_agree"] += 1
                if jv_c and _agree(jv_c.seniority, want_s):
                    stats["jev_seniority_agree"] += 1
        if want_r:
            stats["compared_role"] += 1
            if _agree(row["regex_role_type"], want_r):
                stats["regex_role_agree"] += 1
            if not row["regex_complete"]:
                stats["tail_compared_role"] += 1
                if or_c and _agree(or_c.role_type, want_r):
                    stats["openrouter_role_agree"] += 1
                if jv_c and _agree(jv_c.role_type, want_r):
                    stats["jev_role_agree"] += 1

        per.append({
            "record_id": row["record_id"],
            "source": row["source"],
            "job_title": title,
            "regex_complete": row["regex_complete"],
            "truth_seniority": want_s,
            "truth_role_type": want_r,
            "regex_seniority": row["regex_seniority"],
            "regex_role_type": row["regex_role_type"],
            "openrouter_seniority": getattr(or_c, "seniority", None),
            "openrouter_role_type": getattr(or_c, "role_type", None),
            "jev_seniority": getattr(jv_c, "seniority", None),
            "jev_role_type": getattr(jv_c, "role_type", None),
        })
    stats["rows"] = per
    return stats


# ---------------------------------------------------------------- identify / judge

def _load_json(path: str):
    if not os.path.exists(path):
        return None
    return _read_json(path)


def _load_run(run_dir: str) -> tuple[dict, dict, dict]:
    state = _load_json(os.path.join(run_dir, "state.json")) or {}
    identify = _load_json(os.path.join(run_dir, "responses", "identify-01.json")) or {}
    judge_resp = _load_json(os.path.join(run_dir, "responses", "judge-01.json")) or {}
    write = _load_json(os.path.join(run_dir, "responses", "write-01.json")) or {}
    write_by = {p["key"]: p for p in write.get("people") or []
                if isinstance(p, dict) and "key" in p}
    return state, identify, {"judge": judge_resp, "write_by": write_by}


def research_run_dirs(root: str = RESEARCH_RUNS_DIR) -> list[str]:
    """Every research run that has a stamped identify response. batch-4-acc
    first — that's the accepted pack — then the rest alphabetically, keys
    de-duped by the callers so a rehearsal of the same person doesn't
    count twice."""
    if not os.path.isdir(root):
        return []
    dirs = []
    for name in sorted(os.listdir(root)):
        d = os.path.join(root, name)
        if os.path.isfile(os.path.join(d, "responses", "identify-01.json")):
            dirs.append(d)
    dirs.sort(key=lambda d: (0 if d.endswith("batch-4-acc") else 1, d))
    return dirs


def run_identify(run_dirs: list[str], *, use_jev: bool) -> dict:
    from ..research import identify as identify_mod
    from ..research.state import RunDir

    stats = {
        "n": 0, "identity_agree": 0, "kind_agree": 0, "title_matches_agree": 0,
        "jev_skipped": 0, "jev_seconds": 0.0, "jev_usd": 0.0,
        "jev_schema_ok": 0, "sonnet_schema_ok": 0, "rows": [],
        "runs": [],
    }
    seen: set[str] = set()
    for run_dir in run_dirs:
        state, sonnet, _ = _load_run(run_dir)
        run_id = os.path.basename(run_dir.rstrip("/"))
        run = RunDir(run_id=run_id, label=run_id, root=run_dir)
        sonnet_by = {p["key"]: p for p in sonnet.get("people") or []
                     if isinstance(p, dict) and "key" in p}
        stats["runs"].append(run_id)
        for key, entry in state.get("people", {}).items():
            if key in seen:
                continue
            truth = sonnet_by.get(key)
            if not truth:
                continue
            seen.add(key)
            hits = identify_mod._read_pack(run, key)
            stats["n"] += 1
            if truth.get("identity") in ("confirmed", "collision", "unknown"):
                stats["sonnet_schema_ok"] += 1
            if not use_jev:
                stats["rows"].append({"key": key, "run": run_id,
                                      "truth_identity": truth.get("identity"),
                                      "jev_skipped": "disabled"})
                continue
            got = identify_mod.decide(key, entry, hits)
            meta = got.get("_jev") or {}
            stats["jev_seconds"] += meta.get("seconds") or 0
            stats["jev_usd"] += meta.get("usd") or 0
            skipped = bool(meta.get("skipped"))
            if skipped:
                stats["jev_skipped"] += 1
            if got.get("identity") in ("confirmed", "collision", "unknown") and not skipped:
                stats["jev_schema_ok"] += 1
            if not skipped:
                if got.get("identity") == truth.get("identity"):
                    stats["identity_agree"] += 1
                if (got.get("artifact") or {}).get("kind") == (truth.get("artifact") or {}).get("kind"):
                    stats["kind_agree"] += 1
                if got.get("title_matches") == truth.get("title_matches"):
                    stats["title_matches_agree"] += 1
            stats["rows"].append({
                "key": key,
                "run": run_id,
                "truth_identity": truth.get("identity"),
                "jev_identity": got.get("identity"),
                "truth_kind": (truth.get("artifact") or {}).get("kind"),
                "jev_kind": (got.get("artifact") or {}).get("kind"),
                "truth_title_matches": truth.get("title_matches"),
                "jev_title_matches": got.get("title_matches"),
                "jev_url": (got.get("artifact") or {}).get("url"),
                "truth_url": (truth.get("artifact") or {}).get("url"),
                "skipped": meta.get("skipped"),
                "seconds": meta.get("seconds"),
                "confidence": meta.get("identity_confidence"),
            })
    stats["jev_usd"] = round(stats["jev_usd"], 8)
    stats["jev_seconds"] = round(stats["jev_seconds"], 4)
    return stats


def run_judge(run_dirs: list[str], *, use_jev: bool) -> dict:
    from ..research import judge as judge_mod

    stats = {
        "n": 0, "verdict_agree": 0, "regex_findings": 0,
        "sonnet_rewrite": 0, "jev_rewrite": 0, "sonnet_pass": 0, "jev_pass": 0,
        "jev_skipped": 0, "jev_seconds": 0.0, "jev_usd": 0.0,
        "jev_schema_ok": 0, "sonnet_schema_ok": 0,
        "regex_clears_after_sonnet": 0, "rows": [], "runs": [],
    }
    seen: set[str] = set()
    for run_dir in run_dirs:
        state, _, extra = _load_run(run_dir)
        run_id = os.path.basename(run_dir.rstrip("/"))
        sonnet_by = {p["key"]: p for p in extra["judge"].get("people") or []
                     if isinstance(p, dict) and "key" in p}
        write_by = extra["write_by"]
        if not sonnet_by or not write_by:
            continue
        stats["runs"].append(run_id)
        people = state.get("people", {})
        keys = [k for k in sorted(people)
                if k in write_by and k in sonnet_by and k not in seen]
        batch_hooks = [write_by[k].get("hook") or "" for k in keys]
        for key in keys:
            seen.add(key)
            entry = dict(people[key])
            original = write_by[key].get("hook") or ""
            entry["hook"] = original
            who = judge_mod._who(entry)
            findings = judge_mod.regex_judge(
                original, company=who.get("company", ""),
                domain=who.get("domain", ""),
                tier=judge_mod._effective_tier(entry, who),
            )
            truth = sonnet_by[key]
            stats["n"] += 1
            if findings:
                stats["regex_findings"] += 1
            if truth.get("verdict") in ("pass", "rewrite"):
                stats["sonnet_schema_ok"] += 1
            if truth.get("verdict") == "rewrite":
                stats["sonnet_rewrite"] += 1
            else:
                stats["sonnet_pass"] += 1
            sonnet_hook = (truth.get("hook") or "").strip() or original
            after = judge_mod.regex_judge(
                sonnet_hook, company=who.get("company", ""),
                domain=who.get("domain", ""),
                tier=judge_mod._effective_tier(entry, who),
            )
            if not after:
                stats["regex_clears_after_sonnet"] += 1

            jev_row = None
            if use_jev:
                others = [h for k2, h in zip(keys, batch_hooks) if k2 != key]
                jev_row = judge_mod.decide(key, entry, findings, batch_hooks=others)
                meta = jev_row.get("_jev") or {}
                stats["jev_seconds"] += meta.get("seconds") or 0
                stats["jev_usd"] += meta.get("usd") or 0
                skipped = bool(meta.get("skipped"))
                if skipped:
                    stats["jev_skipped"] += 1
                else:
                    if jev_row.get("verdict") in ("pass", "rewrite"):
                        stats["jev_schema_ok"] += 1
                    if jev_row.get("verdict") == "rewrite":
                        stats["jev_rewrite"] += 1
                    else:
                        stats["jev_pass"] += 1
                    if jev_row.get("verdict") == truth.get("verdict"):
                        stats["verdict_agree"] += 1
            stats["rows"].append({
                "key": key,
                "run": run_id,
                "regex_codes": [f.code for f in findings],
                "sonnet_verdict": truth.get("verdict"),
                "jev_verdict": None if jev_row is None else jev_row.get("verdict"),
                "jev_reasons": None if jev_row is None else jev_row.get("reasons"),
                "sonnet_hook": sonnet_hook,
                "original_hook": original,
                "regex_clears_after_sonnet": not after,
                "skipped": None if jev_row is None else (jev_row.get("_jev") or {}).get("skipped"),
            })
    stats["jev_usd"] = round(stats["jev_usd"], 8)
    stats["jev_seconds"] = round(stats["jev_seconds"], 4)
    return stats


def _print_classify(s: dict) -> None:
    print(f"classify  n={s['n']}  labeled={s.get('labeled', 0)}  "
          f"regex_complete={s['regex_complete']}  tail={s['tail']}")
    cs, cr = s["compared_seniority"] or 1, s["compared_role"] or 1
    ts, tr = s.get("tail_compared_seniority") or 1, s.get("tail_compared_role") or 1
    print(f"  regex       seniority {s['regex_seniority_agree']}/{s['compared_seniority']}  "
          f"role {s['regex_role_agree']}/{s['compared_role']}")
    print(f"  openrouter  tail resolved {s['openrouter_resolved']}/{s['tail']}  "
          f"blank {s['openrouter_blank']}  type_err {s['openrouter_type_error']}  "
          f"{s['openrouter_seconds']}s  "
          f"seniority {s['openrouter_seniority_agree']}/{s.get('tail_compared_seniority', 0)}  "
          f"role {s['openrouter_role_agree']}/{s.get('tail_compared_role', 0)}")
    skip = f"  skipped={s['jev_skipped']}" if s["jev_skipped"] else ""
    print(f"  jev         tail resolved {s['jev_resolved']}/{s['tail']}  "
          f"blank {s['jev_blank']}  type_err {s['jev_type_error']}  "
          f"{s['jev_seconds']}s{skip}  "
          f"seniority {s['jev_seniority_agree']}/{s.get('tail_compared_seniority', 0)}  "
          f"role {s['jev_role_agree']}/{s.get('tail_compared_role', 0)}")
    print(f"  rates       regex sen {s['regex_seniority_agree']/cs:.0%} role {s['regex_role_agree']/cr:.0%}  "
          f"or tail sen {s['openrouter_seniority_agree']/ts:.0%} role {s['openrouter_role_agree']/tr:.0%}")


def _print_identify(s: dict) -> None:
    compared = s["n"] - s["jev_skipped"]
    denom = compared or 1
    print(f"identify  n={s['n']}  compared={compared}  skipped={s['jev_skipped']}  "
          f"identity_agree={s['identity_agree']}/{compared}  "
          f"kind_agree={s['kind_agree']}/{compared}  "
          f"title_matches_agree={s['title_matches_agree']}/{compared}")
    print(f"  schema  sonnet {s['sonnet_schema_ok']}/{s['n']}  "
          f"jev {s['jev_schema_ok']}/{compared}  "
          f"{s['jev_seconds']}s  ${s['jev_usd']}")
    if compared:
        print(f"  rates   identity {s['identity_agree']/denom:.0%}  kind {s['kind_agree']/denom:.0%}")
    else:
        print("  rates   n/a (Jev skipped — TYPESAFE_API_KEY not set)")


def _print_judge(s: dict) -> None:
    compared = s["n"] - s["jev_skipped"]
    denom = compared or 1
    print(f"judge     n={s['n']}  regex_findings={s['regex_findings']}  "
          f"sonnet rewrite/pass {s['sonnet_rewrite']}/{s['sonnet_pass']}  "
          f"jev rewrite/pass {s['jev_rewrite']}/{s['jev_pass']}")
    print(f"  compared={compared}  skipped={s['jev_skipped']}  "
          f"verdict_agree={s['verdict_agree']}/{compared}  "
          f"regex_clears_after_sonnet={s['regex_clears_after_sonnet']}  "
          f"{s['jev_seconds']}s  ${s['jev_usd']}")
    if compared:
        print(f"  rates   verdict {s['verdict_agree']/denom:.0%}")
    else:
        print("  rates   n/a (Jev skipped — TYPESAFE_API_KEY not set)")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="bench_jev", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--classify-n", type=int, default=MIN_CLASSIFY,
                   help="Attio people to sample (live read, default 100)")
    p.add_argument("--finder", default=DEFAULT_FINDER_CSV,
                   help="real finder people.csv to fold into the title sample")
    p.add_argument("--finder-n", type=int, default=MIN_CLASSIFY,
                   help="finder titles to fold in (default 100)")
    p.add_argument("--min-n", type=int, default=MIN_CLASSIFY,
                   help="pad from other finder rosters until the unique "
                        "title sample reaches this (default 100)")
    p.add_argument("--identify-run", default=None,
                   help="single research run dir (default: every run with "
                        "a stamped identify-01.json)")
    p.add_argument("--no-attio", action="store_true",
                   help="skip the live Attio page; still uses finder + research run")
    p.add_argument("--no-openrouter", action="store_true")
    p.add_argument("--no-jev", action="store_true")
    p.add_argument("--label", default="jev-bench")
    args = p.parse_args(argv)

    started = now_iso()
    use_jev = not args.no_jev
    extra: dict = {
        "data": "read — live Attio people, finder roster CSV, research run packs",
        "mock": False,
        "jev_available": jev.available(),
        "openrouter_available": llm.available(),
        "jev_model": jev.DEFAULT_MODEL if jev.available() else None,
        "openrouter_model": "openrouter" if llm.available() else None,
    }

    classify_rows: list[dict] = []
    if not args.no_attio:
        try:
            attio = Attio(dry_run=True)
            classify_rows.extend(sample_attio(attio, args.classify_n))
        except (AttioError, KeyError) as e:
            extra["attio_error"] = str(e)[:300]
            print(f"attio sample skipped: {e}")
    classify_rows.extend(sample_finder(args.finder, args.finder_n))
    # de-dupe titles, keep first source (attio preferred)
    seen = set()
    uniq = []
    for row in classify_rows:
        if row["job_title"] in seen:
            continue
        seen.add(row["job_title"])
        uniq.append(row)
    if len(uniq) < args.min_n:
        uniq.extend(sample_finder_dir(
            FINDER_RUNS_DIR, args.min_n - len(uniq), skip_titles=seen))
        seen = {r["job_title"] for r in uniq}
        extra["finder_padded"] = True
    classify_rows = uniq
    extra["classify_n"] = len(classify_rows)

    extra["classify"] = run_classify(
        classify_rows, use_jev=use_jev, use_openrouter=not args.no_openrouter)
    identify_dirs = ([args.identify_run] if args.identify_run
                     else research_run_dirs())
    extra["identify"] = run_identify(identify_dirs, use_jev=use_jev)
    extra["judge"] = run_judge(identify_dirs, use_jev=use_jev)

    _print_classify(extra["classify"])
    _print_identify(extra["identify"])
    _print_judge(extra["judge"])

    led = Ledger("ingest")  # no closed vocabulary — this isn't an ingest station
    stg = led.stage("bench")
    arrived = (
        extra["classify"]["n"]
        + extra["identify"]["n"]
        + extra["judge"]["n"]
    )
    ids = [f"row-{i}" for i in range(arrived)]
    if ids:
        stg.arrive(ids)
        for rid in ids:
            stg.pass_on(rid)

    path, report = write_report(
        tool="ingest", label=args.label, ledger=led,
        started=started, ended=now_iso(), applied=False, extra=extra,
    )
    print(f"report    {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
