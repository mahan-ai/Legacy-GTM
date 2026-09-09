"""
The six stations as one callable, returning a structured report.

The CLI renders this; the Lambda serialises it. One implementation so the two
can't drift — the same reason Station 2 is one resolver rather than two.

Nothing here writes unless `apply=True`. The default is a dry run in every
caller, including the HTTP one.
"""
from __future__ import annotations

import os
from typing import Callable

from .attio import Attio
from .enrich import enrich_row
from . import llm
from .normalize import normalize
from .queue import Queue
from .resolve import PRELOAD_THRESHOLD, Resolver, resolve_row, should_preload
from .screen import DEFAULT_STALE_DAYS, Screener
from .sources import SOURCES, choose, read_csv
from .write import Writer

# Below this the headers don't look like the mapping we picked — usually a new
# source, or a known one that changed its export. Guessing imports a half-read
# file, which is worse than stopping.
MIN_COVERAGE = 0.45

Progress = Callable[[str], None] | None


def run_pipeline(
    csv_path: str,
    *,
    apply: bool = False,
    source: str | None = None,
    limit: int | None = None,
    batch_label: str | None = None,
    overwrite: bool = False,
    stale_days: int = DEFAULT_STALE_DAYS,
    use_llm: bool = True,
    progress: Progress = None,
) -> dict:
    def say(msg: str) -> None:
        if progress:
            progress(msg)

    rows, headers = read_csv(csv_path)
    mapping, coverage = choose(headers, source)
    if coverage < MIN_COVERAGE and not source:
        return {
            "ok": False,
            "error": "unrecognised_source",
            "message": (
                "The headers don't match any known source well enough to import "
                "safely. Add a mapping, or force one explicitly."
            ),
            "known_sources": sorted(SOURCES),
            "headers": headers[:40],
            "coverage": round(coverage, 3),
        }

    say(f"reading {os.path.basename(csv_path)}")
    kept, dropped = normalize(rows, mapping)
    drops: dict[str, int] = {}
    for d in dropped:
        drops[d.reason] = drops.get(d.reason, 0) + 1

    attio = Attio(dry_run=not apply)
    batch = kept[:limit] if limit else kept

    resolver = Resolver(attio)
    # Size-aware: a small file resolves row by row on the live query paths;
    # a big one indexes the CRM once. Same matches either way.
    if should_preload(len(batch)):
        say("indexing the CRM")
        resolver.preload(progress=lambda m: say(m))
    else:
        say(f"{len(batch)} rows: resolving row by row "
            f"(CRM index starts at {PRELOAD_THRESHOLD} rows)")

    screener = Screener(attio, stale_days=stale_days)
    writer = Writer(attio, resolver,
                    source_batch=batch_label or os.path.basename(csv_path),
                    overwrite=overwrite)
    queue = Queue(attio)

    # Pass 1 — resolve and classify. A domain can only be judged unambiguous
    # once the whole batch is resolved, so nothing is written yet.
    say(f"resolving {len(batch)} rows")
    for i, row in enumerate(batch, 1):
        resolve_row(resolver, row)
        enrich_row(row)
        if i % 250 == 0:
            say(f"resolved {i}/{len(batch)}")

    tail_sent = tail_filled = 0
    if use_llm:
        tail_sent, tail_filled = llm.fill_tail(batch)

    learned, shared_rows = writer.learn_domains(batch)

    # Pass 2 — screen, write, queue.
    say("screening and writing" if apply else "screening (dry run)")
    verdicts = []
    for row in batch:
        verdict = screener.screen(row.person_record, row.company_record, row)
        company, person = writer.write_row(row)
        queue.add(person or row.person_record,
                  company or row.company_record, verdict, row)
        verdicts.append((row, verdict))

    people = [r for r in batch if not r.is_company_only]
    matched = sum(1 for r in batch if r.person_record and not r.review_reason)
    review = [r for r in batch if r.review_reason]
    classified = sum(1 for r in batch if r.seniority and r.role_type)
    eligible = [r for r, v in verdicts if v.eligible]

    suppression: dict[str, int] = {}
    for _, v in verdicts:
        for flag in v.flags:
            key = f"{flag} (flagged, still queued)"
            suppression[key] = suppression.get(key, 0) + 1
        for reason in v.reasons:
            # Collapse the dated ones so the report reads as causes, not dates.
            key = "cooling off (Next Eligible)" if reason.startswith("next_eligible") else reason
            suppression[key] = suppression.get(key, 0) + 1

    w = writer.stats
    q = queue.stats
    return {
        "ok": True,
        "applied": apply,
        "file": os.path.basename(csv_path),
        "source_mapping": mapping.name,
        "coverage": round(coverage, 3),
        "clean": {
            "rows_in": len(rows),
            "kept": len(kept),
            "processed": len(batch),
            "dropped": len(dropped),
            "dropped_by_reason": drops,
        },
        "match": {
            "people": len(people),
            "matched": matched,
            "new": len(people) - matched - len(review),
            "review": len(review),
            "by": {k.replace("matched_", ""): v
                   for k, v in resolver.stats.items() if k.startswith("matched")},
            "company_via_person_link": resolver.stats.get("company_via_person_link", 0),
            "review_examples": [
                {"name": r.name, "reason": r.review_reason} for r in review[:10]
            ],
        },
        "enrich": {
            "classified": classified,
            "by_lookup_table": classified - tail_filled,
            "by_model": tail_filled,
            "model_rows_sent": tail_sent,
            "model": llm.model_name() if tail_sent else None,
        },
        "domains": {
            "learned": learned,
            "refused_shared": len(writer.shared_domains),
            "refused_examples": sorted(writer.shared_domains)[:8],
        },
        "screen": {
            "eligible": len(eligible),
            "suppressed": len(verdicts) - len(eligible),
            "by_reason": dict(sorted(suppression.items(), key=lambda kv: -kv[1])[:8]),
            "campaign_state_feed": not screener.uses_fallback,
            "stale_days": stale_days,
        },
        "write": {
            "companies_created": w.companies_created,
            "companies_updated": w.companies_updated,
            "companies_unchanged": w.companies_unchanged,
            "people_created": w.people_created,
            "people_updated": w.people_updated,
            "people_unchanged": w.people_unchanged,
            "skipped_review": w.skipped_review,
            "blank_fields_filled": dict(
                sorted(w.filled.items(), key=lambda kv: -kv[1])[:10]),
            "failures": w.failures[:10],
        },
        "queue": {
            "queued": q.queued,
            "already_present": q.already_present,
            "suppressed": q.suppressed,
            "list_created": q.list_created,
            "top_segments": dict(
                sorted(q.by_segment.items(), key=lambda kv: -kv[1])[:10]),
        },
        "pending_writes": attio.writes_skipped if not apply else 0,
    }
