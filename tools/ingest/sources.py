"""
Per-source column maps.

Every lead source ships a different CSV schema. A known source maps
deterministically and instantly. An unknown source is *not* guessed at row
level — the header row is shown once, a map is proposed, Luka confirms, and the
source is deterministic forever after. One decision per source, never per file
and never per row.

Adding a source = adding one entry to SOURCES.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field

from .normalize import Row


def _norm(header: str) -> str:
    """Compare headers loosely — sources rename 'Company Name' to 'company_name'
    between exports and it should not count as a new schema."""
    return re.sub(r"[^a-z0-9]+", "", (header or "").lower())


@dataclass
class Mapping:
    """Canonical field -> the source's column names, best candidate first."""

    name: str
    columns: dict[str, list[str]]
    company_attrs: dict[str, list[str]] = field(default_factory=dict)
    # A finder persona row may legitimately carry neither an email nor a
    # LinkedIn URL (a person read off a team page). For such a source the
    # person's identity is full name + company domain (normalize.py).
    name_identity: bool = False

    def _pick(self, raw: dict, canonical: str) -> str | None:
        for candidate in self.columns.get(canonical, []):
            key = self._resolved.get(_norm(candidate))
            if key is not None:
                value = (raw.get(key) or "").strip()
                if value:
                    return value
        return None

    def bind(self, headers: list[str]) -> "Mapping":
        """Resolve our column names against this file's actual headers."""
        self._resolved = {_norm(h): h for h in headers}
        return self

    def to_row(self, index: int, raw: dict) -> Row:
        name = self._pick(raw, "name")
        if not name:
            first = self._pick(raw, "first_name") or ""
            last = self._pick(raw, "last_name") or ""
            name = f"{first} {last}".strip() or None

        row = Row(
            source_index=index,
            raw=raw,
            name=name,
            email=self._pick(raw, "email"),
            linkedin=self._pick(raw, "linkedin"),
            job_title=self._pick(raw, "job_title"),
            seniority=self._pick(raw, "seniority"),
            role_type=self._pick(raw, "role_type"),
            company_name=self._pick(raw, "company_name"),
            company_domain=self._pick(raw, "company_domain") or self._pick(raw, "website"),
            niche_hint=self._pick(raw, "niche_hint"),
            sub_niche_hint=self._pick(raw, "sub_niche_hint"),
            # The finder's own columns. `_pick` returns None for every
            # existing mapping (AMPLE_LEADS/GENERIC declare none of these
            # keys), so this is provably a no-op for sources built before it.
            email_verification=self._pick(raw, "email_verification"),
            slice=self._pick(raw, "slice"),
            outreach_track=self._pick(raw, "outreach_track"),
            bench=self._pick(raw, "bench"),
            target_level=self._pick(raw, "target_level"),
            source_list=self._pick(raw, "source_list"),
            email_convention=self._pick(raw, "email_convention"),
            catch_all=self._pick(raw, "catch_all"),
            persona=self._pick(raw, "persona"),
            found_via=self._pick(raw, "found_via"),
        )
        for attr, candidates in self.company_attrs.items():
            value = next(
                (v for v in (self._pick(raw, f"_ca_{attr}"),) if v), None
            ) or self._pick_any(raw, candidates)
            if value:
                row.company_attrs[attr] = value
        return row

    def _pick_any(self, raw: dict, candidates: list[str]) -> str | None:
        for candidate in candidates:
            key = self._resolved.get(_norm(candidate))
            if key is not None:
                value = (raw.get(key) or "").strip()
                if value:
                    return value
        return None

    def coverage(self, headers: list[str]) -> float:
        """Share of our expected columns this file actually has. Used to detect
        that a 'known' source has changed its export format."""
        present = {_norm(h) for h in headers}
        wanted = {_norm(c) for cands in self.columns.values() for c in cands}
        hits = {_norm(c) for cands in self.columns.values() for c in cands if _norm(c) in present}
        keys = [k for k in self.columns if self.columns[k]]
        return len(hits) / max(len(keys), 1) if wanted else 0.0


# Confirmed against a real Ample Leads export: 2026-07-17, 2,000 rows, 47 cols.
AMPLE_LEADS = Mapping(
    name="ample_leads",
    columns={
        "name": ["Full Name", "Name"],
        "first_name": ["First Name"],
        "last_name": ["Last Name"],
        "email": ["Email", "Email Address"],
        "linkedin": ["LinkedIn", "LinkedIn Url", "Person Linkedin Url"],
        "job_title": ["Title", "Job Title"],
        "seniority": ["Seniority"],
        "role_type": ["Department", "Departments"],
        "company_name": ["Company Name", "Company", "Organization"],
        "company_domain": ["Domain", "Company Domain"],
        "website": ["Website", "Company Website"],
        "niche_hint": ["Industry"],
        # free text about the business; a hint for sub-niche, never authoritative
        "sub_niche_hint": ["Keywords"],
    },
    company_attrs={
        "employees": ["Employees Count", "Employees", "Company Size"],
        "city": ["City", "Company City"],
        "state": ["State", "Company State"],
    },
)

# Fallback for a file we haven't mapped yet. Covers the column names most
# scrapers converge on; if coverage is poor the CLI stops and asks rather than
# silently importing a half-read file.
GENERIC = Mapping(
    name="generic",
    columns={
        "name": ["Full Name", "Name", "Contact Name"],
        "first_name": ["First Name", "Firstname", "Given Name"],
        "last_name": ["Last Name", "Lastname", "Surname", "Family Name"],
        "email": ["Email", "Email Address", "Work Email", "Primary Email"],
        "linkedin": ["LinkedIn", "LinkedIn Url", "Person Linkedin Url", "LinkedIn Profile"],
        "job_title": ["Title", "Job Title", "Position", "Role"],
        "seniority": ["Seniority", "Level"],
        "role_type": ["Department", "Departments", "Function"],
        "company_name": ["Company Name", "Company", "Organization", "Account Name", "Employer"],
        "company_domain": ["Domain", "Company Domain", "Email Domain"],
        "website": ["Website", "Company Website", "Url"],
        "niche_hint": ["Industry", "Vertical", "Sector"],
        "sub_niche_hint": ["Keywords", "Description", "Tags"],
    },
    company_attrs={
        "employees": ["Employees Count", "Employees", "Company Size", "Headcount"],
        "city": ["City", "Company City", "Location"],
        "state": ["State", "Company State", "Region"],
    },
)

# tools/finder's own CSV. Literal snake_case column names ONLY — no friendly
# aliases ('Title', 'Email Address', ...). `coverage()` divides hits by the
# number of declared keys, so a generic alias would let this out-score
# GENERIC on a foreign file; GENERIC must keep scoring exactly 0.62 on
# fixtures/law-fixture.csv (test_ledger_ingest_stations). 'name' is omitted
# entirely — `to_row` already composes first+last when it's absent, so
# declaring it here would only inflate the denominator for nothing.
# email_convention/catch_all are optional columns the finder may add later;
# while absent they simply never pick.
FINDER = Mapping(
    name="finder",
    columns={
        "first_name": ["first_name"], "last_name": ["last_name"],
        "job_title": ["job_title"], "email": ["email"],
        "email_verification": ["email_verification"], "linkedin": ["linkedin"],
        "company_domain": ["company_domain"], "company_name": ["company_name"],
        "slice": ["slice"], "bench": ["bench"], "target_level": ["target_level"],
        "role_type": ["role_type"], "source_list": ["source_list"],
        "email_convention": ["email_convention"], "catch_all": ["catch_all"],
        # Written by the research pass (05-personalize.md), not by the
        # finder proper — optional, same as email_convention/catch_all
        # above: while absent it simply never picks (enrich.slice_for_row
        # then leaves the slice unset and flagged rather than guessing an
        # approach — see the WP2 review's findings 1 and 4 in schema.py,
        # which this mirrors at ingest time).
        "outreach_track": ["outreach_track"],
        # The persona people search's own columns (C1, 2026-10-05). Same
        # literal snake_case rule as everything above. `full_name` is NOT
        # declared: `to_row` composes first+last, and declaring it would let
        # FINDER match a 'Full Name' header on a foreign file.
        "persona": ["persona"],
        "found_via": ["found_via"],
    },
    company_attrs={},
    name_identity=True,
)

SOURCES = {m.name: m for m in (AMPLE_LEADS, GENERIC, FINDER)}


def _sniff_delimiter(sample: str) -> str:
    """Delimiter only.

    We deliberately do NOT use the sniffed dialect wholesale. On a real Ample
    Leads export the sniffer returned `doublequote=False`, which shreds every
    quoted description field containing an escaped quote: 2,000 real rows parsed
    as 2,374, columns slid sideways, and 108 rows arrived with an English word
    where the email should be. The normalize checks caught them as malformed —
    but the damage was upstream, and quieter rows would have imported wrong.

    RFC 4180 doublequote is what exporters actually emit, so take the delimiter
    (genuinely variable) and keep standard quoting rules.
    """
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        return ","


def read_csv(path: str) -> tuple[list[dict], list[str]]:
    # utf-8-sig: Excel exports carry a BOM that otherwise corrupts the first
    # header, so the first column silently never maps.
    with open(path, newline="", encoding="utf-8-sig") as f:
        delimiter = _sniff_delimiter(f.read(64 * 1024))
        f.seek(0)
        reader = csv.DictReader(f, delimiter=delimiter, quotechar='"', doublequote=True)
        rows = list(reader)
        return rows, list(reader.fieldnames or [])


def choose(headers: list[str], explicit: str | None = None) -> tuple[Mapping, float]:
    """Pick the mapping for a file. Returns (mapping, coverage 0-1)."""
    if explicit:
        if explicit not in SOURCES:
            raise KeyError(f"unknown source '{explicit}'. known: {', '.join(SOURCES)}")
        m = SOURCES[explicit]
        return m.bind(headers), m.coverage(headers)
    best, best_score = GENERIC, 0.0
    for m in SOURCES.values():
        score = m.coverage(headers)
        if score > best_score:
            best, best_score = m, score
    return best.bind(headers), best_score
