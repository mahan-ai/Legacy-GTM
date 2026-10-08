"""
The six stations as one callable, returning a structured report. With an
accounts file (C2), a seventh: `stamp` writes companies.people_found_at
(bank.py).

The CLI renders this; the Lambda serialises it. One implementation so the two
can't drift — the same reason Station 2 is one resolver rather than two.

Nothing here writes unless `apply=True`. The default is a dry run in every
caller, including the HTTP one.

This module also carries the ledger plumbing (context/process/e2e-tests.md,
"the law"): every station accounts for its rows, `run.py`'s `cmd_run` uses
the same three helpers below so the two implementations of the station loop
can never disagree about what a code means, only about when they call it.
"""
from __future__ import annotations

import os
from datetime import date
from typing import Callable

from .attio import Attio
from .bank import AccountsFileError, read_accounts_file, stamp_people_found
from .enrich import enrich_row
from . import llm
from . import site_emails
from .ledger import Ledger, LedgerError
from .normalize import normalize
from .queue import Queue
from .reasons import ACCOUNT_STATE_TO_CODE, FLAGS, REASONS
from .report import build_report, now_iso, write_report
from .resolve import PRELOAD_THRESHOLD, Resolver, resolve_row, should_preload
from .screen import DEFAULT_STALE_DAYS, Screener
from .sources import SOURCES, choose, read_csv
from .write import Writer

# Below this the headers don't look like the mapping we picked — usually a new
# source, or a known one that changed its export. Guessing imports a half-read
# file, which is worse than stopping.
MIN_COVERAGE = 0.45

Progress = Callable[[str], None] | None


def new_ledger() -> Ledger:
    return Ledger('ingest', REASONS, FLAGS)


def _run_ledger_step(errors: list[str], fn, *args, **kwargs) -> None:
    """Runs one ledger-accounting step, swallowing a LedgerError into
    `errors` instead of letting it interrupt the real pipeline work. A run
    that hits a broken invariant here is unbalanced, not crashed — `balance()`
    (via `report.build_report`) is what turns that into the exit-1 the CLI
    shows, and it never raises either."""
    try:
        fn(*args, **kwargs)
    except LedgerError as e:
        errors.append(str(e))


def ledger_clean(led: Ledger, n_rows: int, kept: list, dropped: list, batch: list) -> None:
    """Stage `clean`, input `'csv'`.

    Every raw row arrives by its 0-based file position; every `Dropped`
    stops as its own reason with the drop detail carried through; every row
    that made it into `batch` passes; a row Station 1 kept but the `--limit`
    slice left out of `batch` stops as `clean:over_limit` — kept, not lost.
    """
    stage = led.stage('clean', input='csv')
    stage.arrive([f'row:{i}' for i in range(n_rows)])
    for d in dropped:
        stage.stop(f'row:{d.source_index}', f'clean:{d.reason}', detail=d.detail)
    batch_ids = {row.ledger_id for row in batch}
    for row in kept:
        if row.ledger_id in batch_ids:
            stage.pass_on(row)
        else:
            stage.stop(row, 'clean:over_limit')


def ledger_resolved(led: Ledger, batch: list) -> None:
    """Stages `match` and `enrich`. Neither ever stops a row today — a
    resolver miss becomes a new record, not a denial — so both only arrive,
    pass, and flag.

    Call this AFTER the model tail (`llm.fill_tail`) has run, or
    `enrich:unclassified_title` would flag rows the tail was about to fill.
    """
    match = led.stage('match', input='clean')
    match.arrive(batch)
    for row in batch:
        match.pass_on(row)
        if row.review_reason:
            match.flag(row, 'match:needs_review', row.review_reason)

    enrich = led.stage('enrich', input='match')
    enrich.arrive(batch)
    for row in batch:
        enrich.pass_on(row)
        if not row.is_company_only and not (row.seniority and row.role_type):
            enrich.flag(row, 'enrich:unclassified_title')
        # A row's slice may already be set on the CSV (never recomputed) or
        # derived here by `enrich_row` (enrich.slice_for_row) — either way, a
        # flag never touches balance() and a row may carry several, so this
        # is independent of the unclassified-title flag above.
        if getattr(row, 'slice_flag', None):
            enrich.flag(row, row.slice_flag)


def ledger_row(led: Ledger, row, verdict, company, person, queue_outcome, *,
               write_error: str | None = None, queue_enabled: bool = True,
               queue_error: str | None = None) -> None:
    """One row through the last three stations, in the order the code
    already decides them.

    `screen` only ANNOTATES — it never stops a row. A suppressed person was
    never actually stopped at screen (the row keeps going: it is still
    written and enriched, exactly as designed), so stopping it there AND
    passing it at `write` counted the same row twice, once in each stage's
    tally. The suppressed row's one terminal bucket is `queue`, under the
    same code: `queue.add_outcome` returns 'suppressed' for exactly these
    rows, and every code screen found is flagged here on the `screen` stage
    for visibility.

    `write` does NOT chain off `screen` — a suppressed person is still
    written and enriched, so `write` takes its input from `enrich` same as
    `screen` does. `queue` takes its input from `screen` and only exists at
    all when `queue_enabled`: a `--no-queue` run never creates the stage, so
    a suppressed row on that run simply passes `screen` (an annotation, not
    a stop) and `write`, and records no terminal stop anywhere — there is
    nothing to queue into and nothing was queued.
    """
    screen = led.stage('screen', input='enrich')
    screen.arrive(row)
    screen.pass_on(row)          # screen ANNOTATES, it never stops a row
    for code, text in zip(verdict.codes, verdict.reasons):
        screen.flag(row, code, detail=text)
    for code in verdict.flag_codes:
        screen.flag(row, code)

    write = led.stage('write', input='enrich')
    write.arrive(row)
    if write_error:
        write.stop(row, 'write:failed', detail=write_error)
    elif row.review_reason:
        write.stop(row, 'write:conflicting_identity', detail=row.review_reason)
    elif row.is_company_only:
        # Decided on `row.company_domain`, the same fact `Writer.write_company`
        # itself branches on — never on whether `company` came back non-None.
        # A dry run's `Attio.create` always returns None (attio.py), so
        # branching on the record id mislabelled every company-only row as
        # `no_company_key` even when a company WOULD have been created.
        if not row.company_domain:
            write.stop(row, 'write:no_company_key')
        else:
            write.stop(row, 'write:company_only')
    else:
        write.pass_on(row)

    if queue_enabled:
        queue = led.stage('queue', input='screen')
        queue.arrive(row)
        if not verdict.eligible:
            # The suppressed row's ONE terminal bucket. `queue.add_outcome`
            # returns 'suppressed' for exactly these rows.
            queue.stop(row, verdict.codes[0], detail=verdict.reason)
        elif queue_outcome == 'queued':
            queue.pass_on(row)
        elif queue_outcome == 'already_present':
            queue.stop(row, 'queue:already_present')
        elif queue_outcome == 'no_person_record':
            queue.stop(row, 'queue:no_person_record')
        elif queue_outcome == 'bench_no_verified_email':
            queue.stop(row, 'queue:bench_no_verified_email',
                       detail='written and benched; no verified email')
        elif queue_outcome == 'failed':
            queue.stop(row, 'queue:failed', detail=queue_error or '')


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
    label: str | None = None,
    write_run_report: bool = True,
    report_dir: str | None = None,
    accounts_file: str | None = None,
    today: str | None = None,
) -> dict:
    def say(msg: str) -> None:
        if progress:
            progress(msg)

    started = now_iso()
    if limit and accounts_file:
        # Same refusal as the CLI: the stamp would mark accounts whose people
        # fell past the limit as searched, and they would never be found.
        return {"ok": False, "error": "limit_with_accounts_file",
                "message": "limit cannot be combined with accounts_file: the stamp "
                           "would mark accounts whose people were cut as searched"}

    rows, headers = read_csv(csv_path)
    mapping, coverage = choose(headers, source)
    if coverage < MIN_COVERAGE and not source:
        # No station ran, so there's nothing for a ledger to account for and
        # nothing to report — the file was never accepted for import.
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
    # A finder people CSV's team-page addresses ride beside it in an R1
    # facts file (C1 has no email columns); read it when it is there.
    site_report = None
    if getattr(mapping, "name_identity", False):
        site_report = site_emails.attach(kept, csv_path, today or date.today().isoformat())
    drops: dict[str, int] = {}
    for d in dropped:
        drops[d.reason] = drops.get(d.reason, 0) + 1

    # The finder's accounts file (C2) is read before any Attio work, so a
    # malformed one stops the run before a single person is written. The
    # Lambda never passes one.
    accounts = None
    if accounts_file:
        try:
            accounts = read_accounts_file(accounts_file)
        except AccountsFileError as e:
            return {"ok": False, "error": "accounts_file", "message": str(e)}

    attio = Attio(dry_run=not apply)
    batch = kept[:limit] if limit else kept

    led = new_ledger()
    ledger_errors: list[str] = []
    _run_ledger_step(ledger_errors, ledger_clean, led, len(rows), kept, dropped, batch)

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

    _run_ledger_step(ledger_errors, ledger_resolved, led, batch)

    learned, shared_rows = writer.learn_domains(batch)

    # Pass 2 — screen, write, queue.
    say("screening and writing" if apply else "screening (dry run)")
    verdicts = []
    # Accounts where a person failed to write are not stamped (bank.py).
    failed_domains: set[str] = set()
    for row in batch:
        # KNOWN GAP: `run.py`'s CLI loop (`cmd_run`) calls `screener.screen(...)`
        # without a `row` argument. The account-state suppressions still fire
        # there (the company is passed and account_state.py needs no row),
        # but `screen:slice_active` and the `row.bench_reason` marker do not —
        # both need `row` to compare/record the slice. This function (the
        # Lambda path and the tests) passes `row` and gets the full screen.
        verdict = screener.screen(row.person_record, row.company_record, row)
        company, person = writer.write_row(row)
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
        outcome = queue.add_outcome(queue_person,
                                    company or row.company_record, verdict, row)
        queue_error = queue.stats.failures[-1] if outcome == 'failed' and queue.stats.failures else None
        _run_ledger_step(ledger_errors, ledger_row, led, row, verdict,
                         company or row.company_record, queue_person,
                         outcome, write_error=write_error, queue_enabled=True,
                         queue_error=queue_error)
        verdicts.append((row, verdict))

    stamp = None
    if accounts is not None:
        try:
            stamp = stamp_people_found(attio, accounts, led,
                                       today=today or date.today().isoformat(),
                                       failed_domains=failed_domains)
        except LedgerError as e:
            ledger_errors.append(str(e))

    ended = now_iso()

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

    # The account-screen story, derived from the same verdicts above — no new
    # read, no new station. `code_to_state` inverts `ACCOUNT_STATE_TO_CODE`
    # (state name -> screen code) back to code -> state name, because that's
    # the direction a stopped verdict's `codes[0]` runs. `slice_active` and
    # `account_cap` aren't account STATES (an Available account can still
    # stop a person on either), so they're tallied alongside, not folded in.
    code_to_state = {code: state for state, code in ACCOUNT_STATE_TO_CODE.items()}
    by_account_state: dict[str, int] = {}
    slice_active = 0
    account_cap = 0
    for _, v in verdicts:
        if v.eligible or not v.codes:
            continue
        code = v.codes[0]
        state = code_to_state.get(code)
        if state:
            by_account_state[state] = by_account_state.get(state, 0) + 1
        elif code == 'screen:slice_active':
            slice_active += 1
        elif code == 'screen:account_cap':
            account_cap += 1

    w = writer.stats
    q = queue.stats
    report_body = {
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
            "by_account_state": by_account_state,
            "slice_active": slice_active,
            "account_cap": account_cap,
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
            "benched": q.benched,
            "list_created": q.list_created,
            "top_segments": dict(
                sorted(q.by_segment.items(), key=lambda kv: -kv[1])[:10]),
        },
        "pending_writes": attio.writes_skipped if not apply else 0,
        "stamp": stamp or None,
        # team-page addresses beside a finder CSV (site_emails.py): banked
        # as email_verification Unknown, or why not; null without the file
        "site_emails": (dict(site_report, written=w.site_emails_written,
                             skipped=dict(w.site_emails_skipped))
                        if site_report and site_report.get("file") else None),
    }

    run_label = label or batch_label or os.path.basename(csv_path)
    run_report_path = None
    # `ledger_errors` goes in BEFORE the write, not folded into the returned
    # dict afterward — the file on disk is the durable truth (e2e-tests.md
    # §4), so it has to already carry any swallowed LedgerError the moment
    # it's written, not just what `Stage.balance()` alone can see.
    if write_run_report:
        run_report_path, report_dict = write_report(
            tool='ingest', label=run_label, ledger=led, started=started, ended=ended,
            applied=apply, cost={'model_rows_sent': tail_sent}, extra=report_body,
            directory=report_dir, ledger_errors=ledger_errors,
        )
    else:
        report_dict = build_report(
            tool='ingest', label=run_label, ledger=led, started=started, ended=ended,
            applied=apply, cost={'model_rows_sent': tail_sent}, extra=report_body,
            ledger_errors=ledger_errors,
        )

    return {
        **report_body,
        "balanced": report_dict['balanced'],
        "ledger": led.to_dict(),
        "unbalanced": report_dict['unbalanced'],
        "run_report": run_report_path,
        # Set only on a real write failure (a read-only filesystem, e.g. the
        # Lambda's package dir) — report.py's own promise is that this is
        # reported, never raised; a caller (deploy/lambda_handler.py) that
        # never looks at the returned dict is how that promise went unmet.
        "run_report_error": report_dict.get('run_report_error'),
    }
