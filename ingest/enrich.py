"""
Station 3 — Enrich (person side).

Campaign routing needs five inputs: company `niche` + `sub_niche` + `signal`,
and person `seniority` + `role_type`. The company side is already classified.
This module does the person side.

**Lookup table first, model only for the tail.** Job titles are extremely
repetitive — a few dozen patterns cover most of a scraped list — so classifying
every row with an LLM would be paying per-row for an answer a regex already
knows. `classify()` returns `None` when it genuinely can't tell, and those rows
are the only ones worth sending to a model.

Ordering matters inside each table: the first pattern that matches wins, so
narrow patterns are listed before broad ones. "VP of Property Management" is
VP/Director, not Owner, even though both patterns could fire.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Attio option lists. A value not on these is rejected before it can be written.
SENIORITY = ("Owner/Founder", "C-suite", "VP/Director", "Manager", "IC")
ROLE_TYPE = (
    "Executive / Owner", "Operations", "Sales & BD", "Finance",
    "Property Management", "Leasing", "Maintenance / Facilities",
    "Admin / Office", "Other",
)

# (pattern, seniority). First match wins — order is the logic.
SENIORITY_RULES: list[tuple[str, str]] = [
    # Check compound titles before the bare words they contain.
    (r"\b(vice[- ]president|vp|svp|evp|avp)\b", "VP/Director"),
    (r"\b(director|head of|principal)\b", "VP/Director"),
    # The trailing \b is load-bearing: without it `c[eftoi]o` matches the "coo"
    # that starts "coordinator", so every Leasing Coordinator was classified
    # C-suite and routed into executive campaigns.
    # Spell the acronyms out. A character-class shortcut looks tidier and is
    # wrong twice over: `c[eftoi]o` matched the "coo" starting "coordinator"
    # (every Leasing Coordinator became an executive), and widening it to
    # `c[a-z]{1,3}o` swallowed "cargo" and "condo". There are ~a dozen real
    # C-level titles; a list is both shorter to verify and impossible to
    # over-match.
    (r"\b(ceo|cfo|coo|cto|cio|cmo|cro|chro|cco|cpo|cdo|clo|cso|cxo|chief)\b", "C-suite"),
    (r"\b(owner|founder|co[- ]?founder|proprietor|partner|president)\b", "Owner/Founder"),
    (r"\b(managing (member|partner|broker|director))\b", "Owner/Founder"),
    (r"\b(broker[- ]?owner|designated broker)\b", "Owner/Founder"),
    (r"\b(manager|supervisor|lead|foreman)\b", "Manager"),
    (r"\b(coordinator|specialist|associate|assistant|analyst|agent|representative|rep|"
     r"administrator|technician|clerk|receptionist|accountant|bookkeeper)\b", "IC"),
]

# (pattern, role_type). Function beats level: "VP of Leasing" is Leasing.
ROLE_RULES: list[tuple[str, str]] = [
    (r"\b(leasing|lease|tenant relations)\b", "Leasing"),
    (r"\b(property manager|property management|community manager|"
     r"portfolio manager|regional manager|asset manager)\b", "Property Management"),
    (r"\b(maintenance|facilit|engineer|technician|repair|janitor|custodial)\b",
     "Maintenance / Facilities"),
    (r"\b(sales|business development|bd\b|revenue|account executive|broker|realtor|"
     r"agent|growth|marketing)\b", "Sales & BD"),
    (r"\b(financ|account|controller|bookkeep|treasur|payroll|billing|cfo)\b", "Finance"),
    (r"\b(operations|coo\b|logistics|supply)\b", "Operations"),
    (r"\b(admin|office manager|executive assistant|receptionist|clerk|hr\b|"
     r"human resources|recruit)\b", "Admin / Office"),
    (r"\b(owner|founder|co[- ]?founder|president|ceo|chief executive|principal|partner)\b",
     "Executive / Owner"),
]

# Source-provided values arrive in the scraper's own vocabulary. Mapping them is
# free accuracy; anything unmapped is discarded rather than written raw, because
# a value that isn't an Attio option is silently dropped on write anyway.
SOURCE_SENIORITY = {
    "founder": "Owner/Founder", "owner": "Owner/Founder", "c_suite": "C-suite",
    "c-suite": "C-suite", "csuite": "C-suite", "vp": "VP/Director",
    "director": "VP/Director", "head": "VP/Director", "manager": "Manager",
    "senior": "IC", "entry": "IC", "intern": "IC", "partner": "Owner/Founder",
}
SOURCE_ROLE = {
    "c_suite": "Executive / Owner", "master_operations": "Operations",
    "master_finance": "Finance", "master_sales": "Sales & BD",
    "master_marketing": "Sales & BD", "master_engineering": "Maintenance / Facilities",
    "master_human_resources": "Admin / Office", "master_administrative": "Admin / Office",
    "master_legal": "Other", "master_information_technology": "Other",
    "master_consulting": "Other", "master_education": "Other",
}


@dataclass
class Classification:
    seniority: str | None = None
    role_type: str | None = None
    seniority_from: str | None = None   # title | source | None
    role_from: str | None = None

    @property
    def complete(self) -> bool:
        return bool(self.seniority and self.role_type)


def _match(rules: list[tuple[str, str]], text: str) -> str | None:
    for pattern, value in rules:
        if re.search(pattern, text):
            return value
    return None


def classify(
    job_title: str | None,
    source_seniority: str | None = None,
    source_role: str | None = None,
) -> Classification:
    """Deterministic classification. Returns blanks where it can't tell —
    those rows are the ones worth a model call, and nothing else is."""
    out = Classification()
    text = re.sub(r"[^a-z0-9 /&.-]+", " ", (job_title or "").lower())
    text = re.sub(r"\s+", " ", text).strip()

    if text:
        seniority = _match(SENIORITY_RULES, text)
        if seniority:
            out.seniority, out.seniority_from = seniority, "title"
        role = _match(ROLE_RULES, text)
        if role:
            out.role_type, out.role_from = role, "title"

    # The title is the better evidence — it's what the person calls themselves.
    # Source fields are a fallback for whatever the title didn't answer.
    if not out.seniority and source_seniority:
        mapped = SOURCE_SENIORITY.get(source_seniority.strip().lower())
        if mapped:
            out.seniority, out.seniority_from = mapped, "source"
    if not out.role_type and source_role:
        mapped = SOURCE_ROLE.get(source_role.strip().lower())
        if mapped:
            out.role_type, out.role_from = mapped, "source"

    # Guard: never emit a value Attio would reject.
    if out.seniority not in SENIORITY:
        out.seniority, out.seniority_from = None, None
    if out.role_type not in ROLE_TYPE:
        out.role_type, out.role_from = None, None
    return out


def enrich_row(row) -> Classification:
    """Classify a normalized Row in place, so Station 5 writes the resolved
    values rather than the scraper's raw vocabulary."""
    result = classify(row.job_title, row.seniority, row.role_type)
    row.seniority = result.seniority
    row.role_type = result.role_type
    return result
