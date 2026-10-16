"""
Station 5 — Write.

**Company first, then person.** A person's `company` reference has to point at a
record that already exists, so the company is resolved-or-created first and its
id threaded into the person write.

**Merge-safe by default.** Existing values are never clobbered by scraped data:
a field is only filled when it is currently blank. Scraped lists are stale and
frequently wrong, and a human-corrected `job_title` losing to a scraper is a
silent regression nobody reviews. `--overwrite` exists for when you mean it.

All writes go through `Attio.merge()`, which is PUT-by-record-id: it touches
only the fields sent, and never the `matching_attribute` upsert that clears
omitted fields.

**Each company is saved once per run.** Twenty people at one company used to
mean twenty PUTs of the same `source_list` (2026-10-15: 872 company updates
for 94 companies), because every row compared against the record as it was
read before the run. Now the first row at a company writes the values all its
rows carry, and the later rows skip it. `DEDUPE_COMPANY_WRITES=0` in the
environment (or `Writer(dedupe_company_writes=False)`) restores one write per
row.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date

from .attio import Attio
from .normalize import Row, merge_found_via

COMPANIES = "companies"
PEOPLE = "people"

# Attributes we may set from a scraped row. Anything not listed is never touched
# by ingest — enrichment and human edits own the rest.
COMPANY_FIELDS = ("name", "domains", "description", "source_list")
PERSON_FIELDS = ("name", "email_addresses", "linkedin", "job_title", "seniority", "role_type", "target_level")
# The finder's own fields (tools/finder), added onto the same documentation
# tuples rather than a second list — one place names everything ingest may
# touch on each object.
COMPANY_FIELDS += ("email_convention", "catch_all")
PERSON_FIELDS += ("email_verification", "slice", "bench")
# The persona people search (C2, 2026-10-05).
PERSON_FIELDS += ("persona", "found_via")
# One labelling, written as a set the first time a bank-only person (no
# email on file) is banked so persona and role_type never disagree;
# afterwards, and always on an email-bearing record, fill-blank only
# (`_first_banking`).
BANK_LABEL_FIELDS = ("persona", "target_level", "role_type", "job_title")

# Email states that are safe to send TODAY. Two, not one: decisions.md
# (2026-09-14) — "Catch-all domains: Send, capped at one per account per
# cycle, tracked as their own state" — so Catch-all queues exactly like
# Verified here. The per-account cap on catch-all sends is a dispatch-time
# concern (which candidate a run actually pushes), not decided by this
# function; this function only answers "is this person eligible to be
# considered for dispatch at all."
SENDABLE_VERIFICATION = frozenset({"Verified", "Catch-all"})
# A team-page address banked before anything verified it (site_emails.py).
PENDING_GRADE = "Unknown"


def dedupe_company_writes_default() -> bool:
    """The off switch: `DEDUPE_COMPANY_WRITES` set to 0/false/off/no."""
    return (os.environ.get("DEDUPE_COMPANY_WRITES") or "1").strip().lower() \
        not in ("0", "false", "off", "no")


def record_sendable(record: dict | None) -> bool:
    """The stored person has an email and a Verified or Catch-all
    verification — the only kind the Campaign queue may hold."""
    if not record or not (record.get("values") or {}).get("email_addresses"):
        return False
    return Attio.value(record, "email_verification") in SENDABLE_VERIFICATION


def bench_decision(row) -> tuple[bool, str]:
    """(bench, why). True when this person cannot be dispatched today.

    `why` is a REASONS['screen'] code (the account/slice/cap block screen.py
    already computed and left on `row.bench_reason`) or the literal
    'no_verified_email'. `queue.py` imports this so the flag written on the
    person and the queue's refusal to send them can never disagree — one
    function decides both.

    `row.bench_reason` is checked FIRST: a row screen.py already suppressed
    for an account/slice/cap reason is never eligible in the first place
    (`queue.add_outcome`'s `if not verdict.eligible` returns 'suppressed'
    before this is even consulted), but `write_row` still runs write.py on
    every row regardless of eligibility (suppressed people are written and
    enriched too) — so an ineligible row still gets a correct `bench` flag
    stamped on it, not just the eligible ones.

    No email at all always benches — 03-ingest-people.md station 7's rule
    is "queue people without an email too, marked bench." A row that DOES
    carry an email but no `email_verification` value is a different case:
    only the finder's own CSV populates that column at all (sources.py) —
    AMPLE_LEADS and GENERIC never do, so their rows leave it `None`. `None`
    means "we were never told," not "known bad," so it does not bench a row
    that otherwise has an email; benching here means every non-finder file
    would queue nobody. Only an EXPLICIT verification outside
    `SENDABLE_VERIFICATION` — Risky, Invalid, Unknown, reported by a source
    that does verify — benches on this rule.

    A bank row (a name-identity row with no email, C2) is always benched.
    Its `why` is 'banked' when the matched record already holds a sendable
    email, so the queue may still take it, and 'no_verified_email' otherwise,
    so the queue refuses it. One function still decides both the flag and the
    refusal. A bank row held for review has no confirmed record.
    """
    why = getattr(row, "bench_reason", None)
    if why:
        return True, why
    if getattr(row, "name_match", False) and not getattr(row, "email", None):
        record = None if getattr(row, "review_reason", None) else getattr(row, "person_record", None)
        return (True, "banked") if record_sendable(record) else (True, "no_verified_email")
    if not getattr(row, "email", None):
        return True, "no_verified_email"
    verification = getattr(row, "email_verification", None)
    if verification is not None and verification not in SENDABLE_VERIFICATION:
        return True, "no_verified_email"
    return False, ""


@dataclass
class WriteStats:
    companies_created: int = 0
    companies_updated: int = 0
    companies_unchanged: int = 0
    # rows whose company this run had already saved (or created): no write
    companies_repeated: int = 0
    people_created: int = 0
    people_updated: int = 0
    people_unchanged: int = 0
    skipped_review: int = 0
    # team-page addresses (site_emails.py): banked Unknown, or why not
    site_emails_written: int = 0
    site_emails_skipped: dict[str, int] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)
    filled: dict[str, int] = field(default_factory=dict)

    def _fill(self, slug: str) -> None:
        self.filled[slug] = self.filled.get(slug, 0) + 1


def _has(record: dict, slug: str) -> bool:
    return bool((record.get("values") or {}).get(slug))


def _first_banking(row, record: dict) -> bool:
    """The labels are written as a set, overwriting, only the first time a
    bank-only person is banked: a persona row matched to a record with no
    persona and no email. A record that holds an email may already be on
    the Campaign queue or in a sequence, and dispatch segments and the
    planner read its `job_title`, `role_type` and `target_level`, so its
    labels stay merge-safe (fill-blank only), persona included."""
    return (bool(getattr(row, "persona", None)) and not _has(record, "persona")
            and not _has(record, "email_addresses"))


class Writer:
    def __init__(
        self,
        attio: Attio,
        resolver,
        source_batch: str,
        overwrite: bool = False,
        dedupe_company_writes: bool | None = None,
    ) -> None:
        self.attio = attio
        self.resolver = resolver
        self.source_batch = source_batch
        self.overwrite = overwrite
        self.stats = WriteStats()
        self.shared_domains: set[str] = set()
        self.dedupe_company_writes = (dedupe_company_writes_default()
                                      if dedupe_company_writes is None
                                      else dedupe_company_writes)
        # `plan_company_writes`: each company's values, merged over its rows.
        self._company_plan: dict[str, dict] = {}
        # Company record id -> the slugs this run already wrote (or found
        # filled) on it; a later row writes only a slug not in here.
        self._company_done: dict[str, set[str]] = {}
        # Domain -> the company this run created for it (None on a dry run).
        self._company_created: dict[str, dict | None] = {}
        # The ledger's `write` stage reads this right after every write_row —
        # a swallowed exception (see below) is still an accounted stop.
        self.last_error: str | None = None

    # ------------------------------------------------------------------ helper

    def _merge_fields(self, record: dict, proposed: dict) -> dict:
        """Drop anything that would overwrite an existing value."""
        if self.overwrite:
            return {k: v for k, v in proposed.items() if v not in (None, "", [])}
        out = {}
        for slug, value in proposed.items():
            if value in (None, "", []):
                continue
            if _has(record, slug):
                continue
            out[slug] = value
            self.stats._fill(slug)
        return out

    # -------------------------------------------------- learning new domains

    def learn_domains(self, rows: list[Row]) -> tuple[int, int]:
        """Teach Attio the alternate domains this batch revealed.

        Companies genuinely have several domains — rebrands, regional sites,
        franchise offices — and a scraper reports whichever one it hit. Matching
        on a single stored domain therefore misses, and the miss looks like a new
        company. Attio's `domains` is already a multiselect; it just isn't being
        used (zero companies hold more than one today).

        So the fix isn't cleverer matching, it's writing back what we learn: once
        `ahtreit.com` sits on the Ashford record alongside `ashfordinc.com`, the
        next run resolves it by domain and never reaches the fallback. Each
        ingest makes the next one more accurate.

        **The safety rule is a count, not a judgement.** A domain that resolves
        to exactly one company in this batch is that company's alternate domain.
        A domain that resolves to several is a *brand* domain — realtyonegroup.com
        maps to 6 distinct franchise offices, coldwellbankerhomes.com to 3.
        Writing a brand domain onto one office would make every future person at
        any office resolve to that one record, so one bad merge would poison the
        index permanently. Those are flagged and never written.

        Returns (learned, skipped_as_shared).
        """
        owners: dict[str, set[str]] = {}
        for row in rows:
            if row.domain_mismatch and row.company_record:
                owners.setdefault(row.domain_mismatch[0], set()).add(
                    Attio.record_id(row.company_record)
                )

        learned, shared, done = 0, 0, set()
        # Company id -> the full list to write, when companies are saved once.
        pending: dict[str, list[str]] = {}
        for row in rows:
            if not (row.domain_mismatch and row.company_record):
                continue
            domain, existing = row.domain_mismatch
            if len(owners.get(domain, ())) > 1:
                shared += 1
                self.shared_domains.add(domain)
                continue
            company_id = Attio.record_id(row.company_record)
            if (company_id, domain) in done or domain in existing:
                continue
            done.add((company_id, domain))
            # `domains` is a multiselect and merge() replaces it wholesale, so
            # the full list has to be sent — not just the new value. Saved
            # once per company, a second learned domain no longer replaces
            # the first.
            if self.dedupe_company_writes:
                pending.setdefault(company_id, list(existing)).append(domain)
            else:
                self.attio.merge(COMPANIES, company_id, {"domains": existing + [domain]})
            learned += 1
        for company_id, domains in pending.items():
            self.attio.merge(COMPANIES, company_id, {"domains": domains})
        return learned, shared

    # ------------------------------------------------- one save per company

    @staticmethod
    def _company_key(row: Row) -> str | None:
        """The company a row writes: its record id, or its domain when the
        run has yet to create it (Pass 1 resolves every row before any
        create, so all of a new company's rows still read as new)."""
        if row.company_record is not None:
            return Attio.record_id(row.company_record)
        return f"new:{row.company_domain}" if row.company_domain else None

    def plan_company_writes(self, rows: list[Row]) -> int:
        """Merge each company's values over all its rows, in row order,
        before Pass 2 writes anything. Fill-blank keeps the first row's value
        for a slug (the next row would have found it filled); `--overwrite`
        keeps the last (each row would have overwritten the one before). The
        company's first row then writes them all, once. Returns the number
        of companies planned (0 with the switch off)."""
        self._company_plan = {}
        if not self.dedupe_company_writes:
            return 0
        for row in rows:
            key = self._company_key(row)
            if key is None:
                continue
            merged = self._company_plan.setdefault(key, {})
            for slug, value in self._company_values(row).items():
                if value in (None, "", []):
                    continue
                if self.overwrite or slug not in merged:
                    merged[slug] = value
        return len(self._company_plan)

    # ---------------------------------------------------------------- company

    def _company_values(self, row: Row) -> dict:
        proposed = {}
        if row.company_name:
            proposed["name"] = row.company_name
        if row.company_domain:
            proposed["domains"] = [row.company_domain]
        if self.source_batch:
            proposed["source_list"] = self.source_batch
        if row.email_convention:
            proposed["email_convention"] = row.email_convention
        if row.catch_all:
            proposed["catch_all"] = row.catch_all
        return proposed

    def write_company(self, row: Row) -> dict | None:
        proposed = self._company_values(row)
        dedupe = self.dedupe_company_writes

        if row.company_record is None:
            if not row.company_domain:
                # No unique key means we cannot tell this company from another of
                # the same name. Creating it guarantees a duplicate later.
                return None
            if dedupe and row.company_domain in self._company_created:
                # An earlier row of this run created it: this row links to it.
                row.company_record = self._company_created[row.company_domain]
                if row.company_record is None:   # dry run: nothing was made
                    self.stats.companies_repeated += 1
                    return None
            else:
                if dedupe:
                    proposed = self._company_plan.get(f"new:{row.company_domain}", proposed)
                created = self.attio.create(COMPANIES, proposed)
                self.stats.companies_created += 1
                record = created["data"] if created else None
                self.resolver.remember_company(row.company_domain, record)
                row.company_record = record
                if dedupe:
                    self._company_created[row.company_domain] = record
                    if record is not None:
                        self._company_done[Attio.record_id(record)] = set(proposed)
                return record

        record = row.company_record
        record_id = Attio.record_id(record)
        done = self._company_done.get(record_id) if dedupe else None
        if done is None:
            if dedupe:
                proposed = self._company_plan.get(record_id, proposed)
        else:
            # Saved earlier this run: only a value no earlier row carried
            # (none, when `plan_company_writes` ran).
            proposed = {k: v for k, v in proposed.items() if k not in done}
        values = self._merge_fields(record, proposed)
        if values:
            self.attio.merge(COMPANIES, record_id, values)
            self.stats.companies_updated += 1
        elif done is not None:
            self.stats.companies_repeated += 1
        else:
            self.stats.companies_unchanged += 1
        if dedupe:
            # Only after the write succeeded: a failed one leaves the next
            # row of this company to try again.
            self._company_done.setdefault(record_id, set()).update(proposed)
        return record

    # ----------------------------------------------------------------- person

    def write_person(self, row: Row, company: dict | None) -> dict | None:
        if row.is_company_only:
            return None
        # A conflicting-identity row is exactly the case where writing does the
        # damage — it merges two real people. Leave it for review.
        if row.review_reason:
            self.stats.skipped_review += 1
            return None

        proposed: dict = {}
        if row.name:
            # Write the components, not just the string: Attio stores a bare
            # full name as `first_name` too, and dispatch pushes first_name to
            # Instantly — which put "Mitch Walters," at the top of real emails
            # (2026-09-07). Station 1 already split the name.
            if row.first_name and row.last_name:
                proposed["name"] = [{"first_name": row.first_name,
                                     "last_name": row.last_name,
                                     "full_name": row.name}]
            else:
                proposed["name"] = row.name
        if row.email:
            proposed["email_addresses"] = [row.email]
        if row.linkedin:
            proposed["linkedin"] = row.linkedin
        if row.job_title:
            proposed["job_title"] = row.job_title
        # Source-provided seniority/role are hints. They seed a blank field but
        # never beat a classified value — see Station 3.
        if row.seniority:
            proposed["seniority"] = row.seniority
        if row.role_type:
            proposed["role_type"] = row.role_type
        if row.target_level:
            proposed["target_level"] = row.target_level
        if getattr(row, "email_verification", None):
            proposed["email_verification"] = row.email_verification
        if getattr(row, "slice", None):
            proposed["slice"] = row.slice
        if getattr(row, "persona", None):
            proposed["persona"] = row.persona
        # NEVER write bench = False. Merge-safe means we fill blanks, not
        # clear flags — taking a person OFF the bench is the planner's job
        # (WP5), and a merge-mode write that unset the flag would silently
        # un-bench people this run never looked at.
        bench, _why = bench_decision(row)
        if bench:
            proposed["bench"] = True
        if company:
            proposed["company"] = [{"target_object": "companies",
                                    "target_record_id": Attio.record_id(company)}]

        if row.person_record is None:
            if getattr(row, "found_via", None):
                proposed["found_via"] = row.found_via
            site = self._site_email(row, None)
            if site:
                proposed["email_addresses"] = [site]
                proposed["email_verification"] = PENDING_GRADE
            created = self.attio.create(PEOPLE, proposed)
            self.stats.people_created += 1
            record = created["data"] if created else None
            self.resolver.remember_person(row.linkedin, row.email or site, record)
            row.person_record = record
            return record

        record = row.person_record
        values = self._merge_fields(record, proposed)
        if _first_banking(row, record):
            for slug in BANK_LABEL_FIELDS:
                if proposed.get(slug):
                    values[slug] = proposed[slug]
        # found_via merges rather than fills: a second source adds to the
        # list, and nothing already on the record is dropped.
        stored_via = Attio.value(record, "found_via")
        merged_via = merge_found_via(stored_via, getattr(row, "found_via", None))
        if merged_via and merged_via != (stored_via or ""):
            values["found_via"] = merged_via
        # `Attio.value` reads a stored False as None and `_has` sees the
        # False entry as present, so a banked person's bench is set here.
        # Bank rows only (name identity, no email), the same test
        # `bench_decision` uses: a finder row that carries a verified email
        # is not benched by this.
        is_bank_row = getattr(row, "name_match", False) and not row.email
        if is_bank_row and Attio.value(record, "bench") is not True:
            values["bench"] = True
        # `email_addresses` is a multiselect and merge() replaces it wholesale.
        # Writing the one address we matched on would drop every other address
        # the person has — so never rewrite it when the record already has any,
        # even under --overwrite.
        if _has(record, "email_addresses"):
            values.pop("email_addresses", None)
        site = self._site_email(row, record)
        if site:
            values["email_addresses"] = [site]
            if Attio.value(record, "email_verification") != PENDING_GRADE:
                values["email_verification"] = PENDING_GRADE
            self.resolver.remember_person(None, site, record)
        # `_merge_fields` already drops anything that would overwrite an
        # existing value unless `--overwrite` — both writes stay merge-safe
        # by construction. Called out explicitly for `email_verification`
        # because getting this wrong is silent and one-directional: a bounce
        # event sets 'Invalid', and a stale scraped row saying 'Catch-all'
        # (or 'Verified') must never win over it on a later re-run.
        # `--overwrite` still applies here same as any other field — this is
        # about the DEFAULT merge, not a hardcoded exception.
        # Name components only apply via PATCH: PUT (merge) accepts the same
        # body and silently ignores it, which would count a no-op as an update.
        # See CLAUDE.md, "Personal-name components need PATCH".
        name = values.pop("name", None) if isinstance(values.get("name"), list) else None
        record_id = Attio.record_id(record)
        if values:
            self.attio.merge(PEOPLE, record_id, values)
        if name:
            self.attio.append_multiselect(PEOPLE, record_id, {"name": name})
        if values or name:
            self.stats.people_updated += 1
        else:
            self.stats.people_unchanged += 1
        return record

    def _site_email(self, row, record: dict | None) -> str | None:
        """The team-page address to bank on this person, or None. Only on a
        record that holds no email and no grade but `Unknown` (a bounce's
        Invalid, or any address already there, always wins), and only when
        no other Attio person owns the address (addresses are unique).
        Banked as `Unknown`: the contact step verifies it first."""
        site = getattr(row, "site_email", None)
        if not site or row.email:
            return None
        why = None
        if record is not None and _has(record, "email_addresses"):
            why = "record_has_email"
        elif record is not None and Attio.value(record, "email_verification") not in (None, PENDING_GRADE):
            why = "record_graded"
        else:
            owner = self.resolver._person_by_email(site)
            if owner is not None and (record is None
                                      or Attio.record_id(owner) != Attio.record_id(record)):
                why = "owned_by_other"
        if why:
            self.stats.site_emails_skipped[why] = self.stats.site_emails_skipped.get(why, 0) + 1
            row.site_email_outcome = why
            return None
        self.stats.site_emails_written += 1
        row.site_email_outcome = "written"
        return site

    # -------------------------------------------------------------------- row

    def write_row(self, row: Row) -> tuple[dict | None, dict | None]:
        self.last_error = None
        try:
            company = self.write_company(row)
            person = self.write_person(row, company)
            return company, person
        except Exception as e:  # one bad row must not abort a 2,000-row batch
            self.stats.failures.append(f"row {row.source_index}: {e}")
            self.last_error = str(e)[:160]
            return row.company_record, row.person_record
