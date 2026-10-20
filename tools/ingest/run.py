"""
Ingest CLI.

    python3 -m tools.ingest.run inspect  leads.csv            # headers + chosen mapping, no API calls
    python3 -m tools.ingest.run clean    leads.csv            # Station 1 only, shows every drop
    python3 -m tools.ingest.run match    leads.csv            # Stations 1-2, read-only against Attio
    python3 -m tools.ingest.run match    leads.csv --csv out.csv
    python3 -m tools.ingest.run run      leads.csv            # all stations, dry run
    python3 -m tools.ingest.run run      PEOPLE.csv --source finder --accounts-file ACCOUNTS.csv
                                         # bank the finder's persona rows and stamp
                                         # companies.people_found_at (C2), dry run
    python3 -m tools.ingest.run identity IDENTITY.csv     # the finder's name / linkedin
                                         # corrections only, no stamp (C10), dry run

Nothing here writes to Attio unless `run --apply` or `identity --apply` is
passed; every other command is safe to run against production.
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import sys
from datetime import date

from .attio import Attio, AttioError
from .bank import (AccountsFileError, read_accounts_file, read_identity_file,
                   stamp_people_found, write_identity)
from .enrich import enrich_row
from . import llm, site_emails
from .ledger import Ledger, LedgerError
from .normalize import normalize
from .pipeline import ledger_clean, ledger_resolved, ledger_row, new_ledger
from .queue import LIST_NAME, Queue
from .reasons import IDENTITY_FLAGS, IDENTITY_REASONS
from .report import build_report, now_iso, write_report
from .resolve import PRELOAD_THRESHOLD, Resolver, resolve_row, should_preload
from .screen import DEFAULT_STALE_DAYS, Screener
from .sources import SOURCES, choose, read_csv
from .write import Writer

# Below this, the file's headers don't look like the mapping we picked — usually
# a new source, or a known one that changed its export format. Guessing here
# imports a half-read file, which is worse than stopping.
MIN_COVERAGE = 0.45


def _load(path: str, source: str | None):
    rows, headers = read_csv(path)
    mapping, coverage = choose(headers, source)
    return rows, headers, mapping, coverage


def _coverage_guard(mapping, coverage: float, headers: list[str], forced: bool) -> bool:
    print(f"source mapping : {mapping.name}  (header coverage {coverage:.0%})")
    if coverage >= MIN_COVERAGE or forced:
        return True
    print(
        f"\nSTOP — headers don't match any known source well enough.\n"
        f"  known sources: {', '.join(SOURCES)}\n"
        f"  headers seen : {', '.join(headers[:15])}"
        f"{' ...' if len(headers) > 15 else ''}\n\n"
        f"Add a Mapping to tools/ingest/sources.py, or re-run with --source to force one.\n"
        f"Mapping a source is a one-time decision — never per file, never per row."
    )
    return False


def cmd_inspect(args) -> int:
    rows, headers, mapping, coverage = _load(args.csv, args.source)
    print(f"file           : {args.csv}")
    print(f"rows           : {len(rows)}")
    print(f"columns        : {len(headers)}")
    if not _coverage_guard(mapping, coverage, headers, args.source is not None):
        return 1
    print("\nmapped fields:")
    sample = rows[0] if rows else {}
    for canonical in mapping.columns:
        value = mapping._pick(sample, canonical) if sample else None
        state = "ok " if value else "-- "
        preview = f"  e.g. {value[:58]}" if value else ""
        print(f"  {state}{canonical}{preview}")
    unmapped = [h for h in headers if not any(
        h.lower().replace(" ", "") == c.lower().replace(" ", "")
        for cands in mapping.columns.values() for c in cands)]
    if unmapped:
        print(f"\nunmapped columns ({len(unmapped)}): {', '.join(unmapped[:12])}"
              f"{' ...' if len(unmapped) > 12 else ''}")
    return 0


def cmd_clean(args) -> int:
    rows, headers, mapping, coverage = _load(args.csv, args.source)
    if not _coverage_guard(mapping, coverage, headers, args.source is not None):
        return 1
    kept, dropped = normalize(rows, mapping)

    print(f"\nrows in        : {len(rows)}")
    print(f"kept           : {len(kept)}")
    print(f"dropped        : {len(dropped)}")
    if dropped:
        print("\ndropped by reason:")
        for reason, n in collections.Counter(d.reason for d in dropped).most_common():
            print(f"  {n:6}  {reason}")
        print("\nfirst few:")
        for d in dropped[:8]:
            print(f"  row {d.source_index:<6} {d.reason:<22} {d.detail[:48]}")

    company_only = sum(1 for r in kept if r.is_company_only)
    with_li = sum(1 for r in kept if r.linkedin)
    with_email = sum(1 for r in kept if r.email)
    with_domain = sum(1 for r in kept if r.company_domain)
    print(f"\nof the kept rows:")
    print(f"  {with_email:6}  have an email")
    print(f"  {with_li:6}  have a LinkedIn profile")
    print(f"  {with_domain:6}  have a company domain")
    print(f"  {company_only:6}  are company-only (no person)")
    return 0


def cmd_match(args) -> int:
    rows, headers, mapping, coverage = _load(args.csv, args.source)
    if not _coverage_guard(mapping, coverage, headers, args.source is not None):
        return 1
    kept, dropped = normalize(rows, mapping)
    print(f"\nrows in {len(rows)} -> kept {len(kept)}, dropped {len(dropped)}")

    try:
        attio = Attio(dry_run=True)
    except AttioError as e:
        print(f"\nSTOP — {e}")
        return 1

    limit = args.limit or len(kept)
    batch = kept[:limit]
    print(f"resolving {len(batch)} rows against Attio (read-only)...\n")

    resolver = Resolver(attio)
    out = []
    for i, row in enumerate(batch, 1):
        company, person = resolve_row(resolver, row)
        out.append((row, company, person))
        if i % 200 == 0:
            print(f"  {i}/{len(batch)}")

    people = [r for r in batch if not r.is_company_only]
    matched = sum(1 for _, _, p in out if p.matched)
    review = sum(1 for _, _, p in out if p.needs_review)
    new_people = len(people) - matched - review
    co_matched = sum(1 for _, c, _ in out if c.matched)
    co_review = sum(1 for _, c, _ in out if c.needs_review)

    print(f"\n{'people':<16}{len(people):>7}")
    print(f"  matched       {matched:>7}   ({matched/max(len(people),1):.0%})")
    print(f"  would create  {new_people:>7}")
    print(f"  review        {review:>7}")
    print(f"\n{'companies':<16}{len(batch):>7}")
    print(f"  matched       {co_matched:>7}")
    print(f"  would create  {len(batch)-co_matched-co_review:>7}")
    print(f"  review        {co_review:>7}")

    by = collections.Counter(p.matched_by for _, _, p in out if p.matched_by)
    if by:
        print("\nmatched by (cascade order matters — see resolve.py):")
        for key, n in by.most_common():
            print(f"  {n:6}  {key}")

    flagged = [(r, p) for r, _, p in out if p.needs_review]
    if flagged:
        print(f"\nreview siding ({len(flagged)}) — never auto-merged:")
        for row, res in flagged[:10]:
            print(f"  {(row.name or row.company_name or '?')[:34]:<34} {res.reason}")

    if args.csv_out:
        with open(args.csv_out, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["row", "name", "email", "linkedin", "company", "domain",
                        "person_status", "matched_by", "company_status", "review_reason"])
            for row, company, person in out:
                status = ("review" if person.needs_review
                          else "matched" if person.matched
                          else "company_only" if row.is_company_only else "new")
                w.writerow([
                    row.source_index, row.name, row.email, row.linkedin,
                    row.company_name, row.company_domain, status,
                    person.matched_by or "", "matched" if company.matched else "new",
                    row.review_reason or "",
                ])
        print(f"\nwrote {args.csv_out}")

    lookups = len(resolver._by_domain) + len(resolver._by_linkedin) + len(resolver._by_email)
    print(f"\ndistinct Attio lookups: {lookups} for {len(batch)} rows "
          f"(cache saved {max(0, len(batch) * 3 - lookups)} calls)")
    return 0


def cmd_run(args) -> int:
    """All six stations. Dry run unless --apply."""
    started = now_iso()
    if args.limit and args.accounts_file:
        # The stamp would mark every account in the file as searched while
        # the people past row N were never banked: the planner would then
        # never send those accounts back to the finder.
        print("\nSTOP — --limit cannot be combined with --accounts-file: the stamp "
              "would mark accounts whose people were cut as searched")
        return 2
    rows, headers, mapping, coverage = _load(args.csv, args.source)
    if not _coverage_guard(mapping, coverage, headers, args.source is not None):
        return 1

    # -- Station 1 --------------------------------------------------------
    kept, dropped = normalize(rows, mapping)
    print(f"\n1 CLEAN    {len(rows)} rows -> {len(kept)} kept, {len(dropped)} dropped")
    # A finder people CSV's team-page addresses ride beside it in an R1
    # facts file (C1 has no email columns), exactly as pipeline.run_pipeline
    # reads them; without this the batch CLI dropped them silently (2026-10-09).
    site_report = None
    if getattr(mapping, "name_identity", False):
        site_report = site_emails.attach(kept, args.csv, date.today().isoformat())
        print(f"           team-page emails: {site_report['matched']} matched of "
              f"{site_report['facts']} facts ({site_report['file'] or 'no facts file'})")
    for reason, n in collections.Counter(d.reason for d in dropped).most_common(5):
        print(f"             {n:6}  {reason}")

    # Read before any Attio work: a malformed accounts file stops the run
    # before a single person is written.
    accounts = None
    if args.accounts_file:
        try:
            accounts = read_accounts_file(args.accounts_file)
        except AccountsFileError as e:
            print(f"\nSTOP — {e}")
            return 1

    try:
        attio = Attio(dry_run=not args.apply)
    except AttioError as e:
        print(f"\nSTOP — {e}")
        return 1

    mode = "APPLY — writing to Attio" if args.apply else "DRY RUN — nothing is written"
    print(f"\n{'='*62}\n{mode}\n{'='*62}")

    batch = kept[: args.limit] if args.limit else kept

    # The ledger law (context/process/e2e-tests.md): every station accounts
    # for arrived = passed + stopped. This is a second, deliberate
    # implementation of the station loop from pipeline.run_pipeline — they
    # share only the ledger helpers, never the loop itself.
    led = new_ledger()
    ledger_error: LedgerError | None = None
    try:
        ledger_clean(led, len(rows), kept, dropped, batch)
    except LedgerError as e:
        ledger_error = e

    resolver = Resolver(attio)
    # Bulk runs index the whole CRM once instead of paying three round trips per
    # row (3.2s/row = ~106min on this file). Small files skip the index and
    # resolve row by row on the live paths. The event path never preloads.
    if not args.no_preload and should_preload(len(batch)):
        resolver.preload(progress=lambda m: print(f"  [preload] {m}"))
    else:
        print(f"  {len(batch)} rows: resolving row by row "
              f"(CRM index starts at {PRELOAD_THRESHOLD} rows)")
    screener = Screener(attio, stale_days=args.stale_days)
    writer = Writer(attio, resolver, source_batch=args.batch or os.path.basename(args.csv),
                    overwrite=args.overwrite)
    queue = Queue(attio)

    # Pass 1 — resolve and classify everything. Domains can only be judged
    # unambiguous once the whole batch is resolved, so nothing is written yet.
    for i, row in enumerate(batch, 1):
        resolve_row(resolver, row)          # Station 2
        enrich_row(row)                     # Station 3
        if i % 250 == 0:
            print(f"  ...resolved {i}/{len(batch)}")

    # Station 3 tail — only the rows the lookup table couldn't answer reach a
    # model, and only if one is configured. No key = blanks for review.
    tail_sent = tail_filled = 0
    if not args.no_llm:
        tail_sent, tail_filled = llm.fill_tail(batch)

    # AFTER the tail fill, or `enrich:unclassified_title` would flag rows the
    # tail was about to fill.
    try:
        ledger_resolved(led, batch)
    except LedgerError as e:
        ledger_error = ledger_error or e

    learned, shared = writer.learn_domains(batch)
    # Each company saved once, with the values all its rows carry
    # (2026-10-16; DEDUPE_COMPANY_WRITES=0 switches it off).
    writer.plan_company_writes(batch)

    # Pass 2 — screen, write, queue.
    verdicts = []
    # Accounts where a person failed to write are not stamped (bank.py).
    failed_domains: set[str] = set()
    for row in batch:
        # Screened before writing, so a suppressed person is still written and
        # enriched — they just aren't queued. `row` is passed exactly as
        # run_pipeline passes it, so the slice check and the row's own target
        # level count here too (bug sweep 2026-10-09 #33).
        verdict = screener.screen(row.person_record, row.company_record, row)
        company, person = writer.write_row(row)                       # Station 5
        write_error = writer.last_error
        if write_error and row.company_domain:
            failed_domains.add(row.company_domain)
        # `row.person_record` on a conflicting-identity row is only the
        # candidate the resolver refused to confirm (resolve.py) — exactly
        # the record `Writer.write_person` just declined to touch (write.py).
        # Falling back to it here would stage the person we refused to write
        # for outreach. Screen doesn't know about `review_reason` (it can
        # still mark the row eligible), so this has to be the gate.
        queue_person = None if row.review_reason else (person or row.person_record)
        outcome = None
        if not args.no_queue:
            outcome = queue.add_outcome(queue_person,                 # Station 6
                                        company or row.company_record, verdict, row)
        queue_error = None
        if outcome == 'failed' and queue.stats.failures:
            queue_error = queue.stats.failures[-1]
        try:
            ledger_row(led, row, verdict, company or row.company_record,
                      queue_person, outcome or 'suppressed',
                      write_error=write_error, queue_enabled=not args.no_queue,
                      queue_error=queue_error)
        except LedgerError as e:
            ledger_error = ledger_error or e
        verdicts.append((row, verdict))

    stamp = None
    if accounts is not None:
        try:
            stamp = stamp_people_found(attio, accounts, led, today=date.today().isoformat(),
                                       failed_domains=failed_domains)
        except LedgerError as e:
            ledger_error = ledger_error or e

    people = [r for r in batch if not r.is_company_only]
    matched = sum(1 for r in batch if r.person_record and not r.review_reason)
    review = sum(1 for r in batch if r.review_reason)
    print(f"\n2 MATCH    {len(people)} people -> {matched} matched, "
          f"{len(people)-matched-review} new, {review} review")
    for key, n in collections.Counter(
        k for k, v in resolver.stats.items() for _ in range(v) if k.startswith("matched")
    ).most_common():
        print(f"             {n:6}  {key}")

    classified = sum(1 for r in batch if r.seniority and r.role_type)
    deterministic = classified - tail_filled
    print(f"\n3 ENRICH   {classified}/{len(batch)} person rows classified")
    print(f"             {deterministic:6}  lookup table — no model call")
    if tail_sent:
        print(f"             {tail_filled:6}  model tail ({llm.model_name()}), "
              f"{tail_sent} sent")
    elif not args.no_llm and not llm.available():
        print(f"             {len(batch)-classified:6}  left blank "
              f"(no OPENROUTER_API_KEY — set one to classify the tail)")

    via_link = resolver.stats.get("company_via_person_link", 0)
    if via_link:
        print(f"           {via_link} companies matched via the person's existing "
              f"employer,\n           not by domain — would have been duplicates")
        for row in [r for r in batch if r.domain_mismatch][:4]:
            csv_domain, stored = row.domain_mismatch
            print(f"             {str(row.company_name)[:28]:<28} csv={csv_domain} "
                  f"stored={stored}")

    if learned or shared:
        print(f"           {learned} alternate domains learned onto existing companies")
        print(f"           {len(writer.shared_domains)} refused as shared brand domains "
              f"(would merge distinct offices):")
        for d in sorted(writer.shared_domains)[:3]:
            print(f"             {d}")

    eligible = sum(1 for _, v in verdicts if v.eligible)
    print(f"\n4 SCREEN   {eligible} eligible, {len(verdicts)-eligible} suppressed")
    if screener.uses_fallback:
        print("             (no campaign-state feed — an Active enrollment with no")
        print(f"              contact in {args.stale_days}d is treated as dead, not blocking)")
    supp = collections.Counter(r for _, v in verdicts for r in v.reasons)
    for reason, n in supp.most_common(6):
        print(f"             {n:6}  {reason.split(' ')[0] if reason[0].isdigit() else reason}")

    w = writer.stats
    print(f"\n5 WRITE    companies  {w.companies_created} created, "
          f"{w.companies_updated} updated, {w.companies_unchanged} unchanged"
          + (f", {w.companies_repeated} rows at a company already saved this run"
             if w.companies_repeated else ""))
    print(f"           people     {w.people_created} created, "
          f"{w.people_updated} updated, {w.people_unchanged} unchanged, "
          f"{w.skipped_review} skipped (review)")
    if w.filled:
        print("           blank fields that would be filled:")
        for slug, n in sorted(w.filled.items(), key=lambda kv: -kv[1])[:6]:
            print(f"             {n:6}  {slug}")
    if site_report is not None:
        print(f"           team-page emails banked Unknown: {w.site_emails_written}, "
              f"skipped {dict(w.site_emails_skipped)}")
    for f in w.failures[:5]:
        print(f"           FAIL {f}")

    q = queue.stats
    if args.no_queue:
        print(f"\n6 QUEUE    skipped (--no-queue) — {eligible} eligible people were "
              f"written and enriched\n           but not staged on '{LIST_NAME}'")
    else:
        print(f"\n6 QUEUE    {q.queued} queued, {q.already_present} already there, "
              f"{q.suppressed} suppressed")
        if q.list_created:
            print(f"           created the '{LIST_NAME}' list")
        if q.by_segment:
            print("           top segments (agent picks a campaign per segment):")
            for seg, n in sorted(q.by_segment.items(), key=lambda kv: -kv[1])[:6]:
                print(f"             {n:6}  {seg}")

    if stamp is not None:
        done = stamp.get("stamped", stamp.get("would_stamp", 0))
        verb = "stamped" if args.apply else "would stamp"
        print(f"\n7 STAMP    {stamp['accounts']} accounts, {done} {verb} "
              f"people_found_at = {stamp['date']}")
        for code, n in sorted(stamp["by_reason"].items(), key=lambda kv: -kv[1]):
            print(f"             {n:6}  {code}")
        if stamp["names_fixed"] or stamp["linkedins_fixed"] or stamp["binned"] or stamp["stale"]:
            print(f"           in the same PUT: {stamp['names_fixed']} company names, "
                  f"{stamp['linkedins_fixed']} company LinkedIn pages (C10), "
                  f"{stamp['binned']} binned (icp_status Unreachable); "
                  f"{stamp['stale']} not written, Attio changed after the finder read it")
            _print_fixes(led, "stamp")

    if not args.no_queue or stamp is not None:
        if not args.apply:
            print(f"\n{attio.writes_skipped} writes suppressed by dry run. "
                  f"Re-run with --apply to commit.")
    throttled = getattr(attio, "throttled", 0)
    if throttled:
        print(f"\nAttio throttled {throttled} calls (429, retried)")

    # -- ledger + run report ----------------------------------------------
    # `ledger_error` goes in BEFORE the report is built, not checked
    # separately afterward — the file on disk is the durable truth
    # (e2e-tests.md §4), so it has to already carry any swallowed
    # LedgerError the moment it's written, not just what a stage's own
    # `balance()` can see. A `flag()`/`stop()` call with a code missing from
    # reasons.py raises without ever touching a stage's passed/stopped
    # counts, so the stage looks balanced even though a row's accounting is
    # incomplete.
    ended = now_iso()
    ledger_errors = [str(ledger_error)] if ledger_error else []
    extra = {
        'stamp': stamp,
        'site_emails': (dict(site_report, written=w.site_emails_written,
                             skipped=dict(w.site_emails_skipped))
                        if site_report is not None else None),
        # One save per company (2026-10-16): with it on, `created` +
        # `updated` + `unchanged` count each company once, and `repeated`
        # the rows that found their company already saved.
        'company_writes': {'created': w.companies_created, 'updated': w.companies_updated,
                           'unchanged': w.companies_unchanged,
                           'repeated': w.companies_repeated,
                           'once_per_run': writer.dedupe_company_writes},
        # C2: 429s the Attio client retried (absent = 0).
        'throttled': {'attio': throttled},
    }
    if not args.no_report:
        path, report_dict = write_report(
            tool='ingest', label=args.label or os.path.basename(args.csv),
            ledger=led, started=started, ended=ended, applied=args.apply,
            cost={'model_rows_sent': tail_sent}, ledger_errors=ledger_errors,
            extra=extra,
        )
        print(f"\nrun report: {path}")
    else:
        report_dict = build_report(
            tool='ingest', label=args.label or os.path.basename(args.csv),
            ledger=led, started=started, ended=ended, applied=args.apply,
            cost={'model_rows_sent': tail_sent}, ledger_errors=ledger_errors,
            extra=extra,
        )

    if not report_dict['balanced']:
        print(led.render(), file=sys.stderr)
        for e in report_dict['unbalanced']:
            print(e, file=sys.stderr)
        return 1

    stages = led.to_dict()
    clean_stage = next((s for s in stages if s['name'] == 'clean'), None)
    queue_stage = next((s for s in stages if s['name'] == 'queue'), None)
    arrived = clean_stage['arrived'] if clean_stage else 0
    passed = queue_stage['passed'] if queue_stage else 0
    stopped_total = sum(len(s['stopped']) for s in stages)
    print(f"ledger: balanced — {arrived} rows in, {passed} queued, "
          f"{stopped_total} stopped with a reason")
    return 0


def _print_fixes(led: Ledger, stage: str, limit: int = 20) -> None:
    """The name / linkedin corrections a stage wrote (or would write), and
    the stale ones it held back (flags, and an identity row's stale stop)."""
    s = next((s for s in led.to_dict() if s["name"] == stage), {})
    fixes = [f for f in s.get("flags", [])
             if f["reason"].endswith(("_fixed", "_stale", ":binned", ":icp_set"))]
    fixes += [x for x in s.get("stopped", []) if x["reason"].endswith(":stale")]
    for f in fixes[:limit]:
        if f["reason"].endswith((":binned", ":icp_set")):
            print(f"             {f['reason'].split(':', 1)[1]:<14}  {f['detail'][:220]}")
            continue
        field, _, kind = f["reason"].split(":", 1)[1].rpartition("_")
        label = field if kind == "fixed" else f"{field} stale".strip()
        print(f"             {label:<14}  {f['detail'][:220]}")
    if len(fixes) > limit:
        print(f"             ... {len(fixes) - limit} more in the run report")


def cmd_identity(args) -> int:
    """C10: write the finder's name / linkedin corrections from its identity
    CSV, for accounts searched before the identity station existed. No
    people_found_at, no people_found. Dry run unless --apply."""
    started = now_iso()
    try:
        rows = read_identity_file(args.csv)
    except AccountsFileError as e:
        print(f"\nSTOP — {e}")
        return 1
    try:
        attio = Attio(dry_run=not args.apply)
    except AttioError as e:
        print(f"\nSTOP — {e}")
        return 1

    mode = "APPLY — writing to Attio" if args.apply else "DRY RUN — nothing is written"
    print(f"{'='*62}\n{mode}\n{'='*62}")

    led = Ledger("ingest", IDENTITY_REASONS, IDENTITY_FLAGS)
    ledger_errors: list[str] = []
    result = None
    try:
        result = write_identity(attio, rows, led)
    except LedgerError as e:
        ledger_errors.append(str(e))

    if result is not None:
        done = result.get("written", result.get("would_write", 0))
        verb = "written" if args.apply else "would write"
        print(f"\nIDENTITY   {result['accounts']} accounts, {done} {verb}: "
              f"{result['names_fixed']} company names, "
              f"{result['linkedins_fixed']} company LinkedIn pages, "
              f"{result['binned']} binned (icp_status Unreachable), "
              f"{result['icp_set']} ICP verdicts on blank accounts; "
              f"{result['stale']} not written, Attio changed after the finder read it")
        for code, n in sorted(result["by_reason"].items(), key=lambda kv: -kv[1]):
            print(f"             {n:6}  {code}")
        _print_fixes(led, "identity")
    if not args.apply:
        print(f"\n{attio.writes_skipped} writes suppressed by dry run. "
              f"Re-run with --apply to commit.")

    path, report_dict = write_report(
        tool="ingest", label=args.label or os.path.basename(args.csv),
        ledger=led, started=started, ended=now_iso(), applied=args.apply,
        ledger_errors=ledger_errors,
        extra={"identity": result, "throttled": {"attio": getattr(attio, "throttled", 0)}},
    )
    print(f"\nrun report: {path}")
    if not report_dict["balanced"]:
        print(led.render(), file=sys.stderr)
        for e in report_dict["unbalanced"]:
            print(e, file=sys.stderr)
        return 1
    stopped = sum(len(s["stopped"]) for s in report_dict["stages"])
    print(f"ledger: balanced — {len(rows)} accounts in, {stopped} stopped with a reason")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="ingest", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, helptext in (
        ("inspect", cmd_inspect, "show headers and the chosen mapping; no API calls"),
        ("clean", cmd_clean, "Station 1 only — map, clean, and report every drop"),
        ("match", cmd_match, "Stations 1-2 — resolve against Attio, read-only"),
        ("run", cmd_run, "all six stations; dry run unless --apply"),
    ):
        s = sub.add_parser(name, help=helptext)
        s.add_argument("csv")
        s.add_argument("--source", help=f"force a mapping ({', '.join(SOURCES)})")
        if name in ("match", "run"):
            s.add_argument("--limit", type=int, help="only process the first N rows")
        if name == "match":
            s.add_argument("--csv-out", dest="csv_out", help="write per-row results")
        if name == "run":
            # --apply is the only thing in this CLI that mutates the CRM, and it
            # is never the default.
            s.add_argument("--apply", action="store_true",
                           help="actually write to Attio (default: dry run)")
            s.add_argument("--overwrite", action="store_true",
                           help="let scraped values replace existing ones "
                                "(default: only fill blanks)")
            s.add_argument("--batch", help="source_batch label (default: the filename)")
            s.add_argument("--no-llm", dest="no_llm", action="store_true",
                           help="skip the model tail; leave unresolved titles blank")
            # Enriching a file and queueing it for outreach are separate
            # decisions. An off-niche list is still worth cleaning up in the
            # CRM; it just shouldn't be staged for sending.
            s.add_argument("--no-queue", dest="no_queue", action="store_true",
                           help="write and enrich, but don't stage anyone on the "
                                f"'{LIST_NAME}' list")
            s.add_argument("--no-preload", dest="no_preload", action="store_true",
                           help="query per row instead of indexing the CRM first "
                                "(much slower in bulk; matches the event path)")
            s.add_argument("--stale-days", dest="stale_days", type=int,
                           default=DEFAULT_STALE_DAYS,
                           help="an Active enrollment older than this stops blocking")
            s.add_argument("--accounts-file", dest="accounts_file",
                           help="the finder's accounts.csv (record_id,company_domain,"
                                "people_found, then the optional identity columns): "
                                "stamp companies.people_found_at = today on every "
                                "account in it, with its name / linkedin corrections")
            s.add_argument("--label", help="run-report label (default: the csv basename)")
            s.add_argument("--no-report", dest="no_report", action="store_true",
                           help="skip writing the run report to tools/ingest/runs/")
        s.set_defaults(fn=fn)

    s = sub.add_parser("identity", help="write the finder's company name / linkedin "
                                        "corrections (C10), the bin, and the ICP "
                                        "pre-check's verdict on blank accounts; dry run "
                                        "unless --apply")
    s.add_argument("csv", help="the finder's identity CSV (record_id,company_domain,"
                               "attio_name,site_name,name_source,name_action,"
                               "attio_linkedin,linkedin,linkedin_source,"
                               "linkedin_action,detail[,confirmed_by,attio_icp_status,"
                               "icp_verdict,icp_evidence])")
    s.add_argument("--apply", action="store_true",
                   help="actually write to Attio (default: dry run)")
    s.add_argument("--label", help="run-report label (default: the csv basename)")
    s.set_defaults(fn=cmd_identity)

    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except FileNotFoundError as e:
        print(f"STOP — {e}")
        return 1
    except (AttioError, KeyError) as e:
        print(f"STOP — {e}")
        return 1


if __name__ == "__main__":
    from tools import observe  # code failures -> Better Stack (2026-10-19)
    sys.exit(observe.run(main, tool='ingest.run'))
