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


# Mirrors schema.FUNCTION exactly — same five keys, same tokens. A slice
# the router cannot route (04-decision-layer.md) is useless, so this table
# has to stay byte-identical to the one schema.py's backfill uses.
FUNCTION = {
    "Operations": "Ops",
    "Property Management": "Ops",
    "Executive / Owner": "Ops",
    "Leasing": "Leasing",
    "Maintenance / Facilities": "Maintenance",
}
# Approach token per slice, read from the person's `outreach_track` — the
# lane — never a hardcoded value. Byte-identical to
# `schema.OUTREACH_TRACK_TO_APPROACH`: a slice the router cannot route is
# useless, so both places that ever compute one must agree.
#
# This used to be `DEFAULT_APPROACH = "sales"`, applied to every L1-L3 row
# and left the approach token off L4 rows entirely — the exact hardcoding
# the WP2 review already caught and fixed in `schema.py` (01-crm-schema.md
# §2): the value was wrong and permanent for any non-sales person
# (`slice:already_set` never lets a later backfill correct it), and two
# L3/L4 people at one account in different lanes collapsed onto the same
# `.../sales` slice, breaking "one active person per slice"
# (account_state.slices_collide). Reading the real lane fixes both, at
# ingest time same as at backfill time.
OUTREACH_TRACK_TO_APPROACH = {
    "Direct Sale": "sales",
    "Podcast": "podcast",
    "Mentorship": "mentorship",
    "Content advice": "content",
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


def slice_for_row(row) -> tuple[str | None, str | None]:
    """(slice, flag_code). Pure, no network. First rule that matches wins.

    Mirrors `schema.slice_for` exactly: no level is deferred by
    construction — function, level AND approach are all required, and
    approach always comes from `row.outreach_track`, never guessed. Most
    rows are ingested before the research pass has reached them, so most
    rows simply have no `outreach_track` yet and stay slice-less
    (`enrich:slice_no_outreach_track`) until it's written and
    `schema.backfill_slice` picks the person up — same story for L1 as for
    L4, not an L4-only carve-out any more.

    A source's `slice` column is only trusted whole — function AND level
    AND approach, three non-empty tokens. The finder emits a two-token
    `function/level` slice on a run with no `--demand` file (rank.py: the
    approach is genuinely unknown, not a guess), and that partial slice
    must never be written to Attio as if it were complete — the 2026-09-15
    defect was exactly this, one token short of that: finder used to fill
    the missing approach with a hardcoded `sales` default and this
    function then passed it straight through. A two-token (or blank) slice
    falls through to the same derivation every other slice-less row gets,
    off `row.role_type`/`row.target_level`/`row.outreach_track` — never a
    hardcoded approach of its own.
    """
    if row.slice and len([t for t in row.slice.split('/') if t]) >= 3:
        return row.slice, None
    if not row.role_type or row.role_type not in FUNCTION:
        return None, "enrich:slice_no_function"
    if not row.target_level:
        return None, "enrich:slice_no_level"
    track = getattr(row, "outreach_track", None)
    if not track:
        return None, "enrich:slice_no_outreach_track"
    if track not in OUTREACH_TRACK_TO_APPROACH:
        return None, "enrich:slice_unmapped_outreach_track"
    return f"{FUNCTION[row.role_type]}/{row.target_level}/{OUTREACH_TRACK_TO_APPROACH[track]}", None


def enrich_row(row) -> Classification:
    """Classify a normalized Row in place, so Station 5 writes the resolved
    values rather than the scraper's raw vocabulary.

    A source-supplied canonical value wins over the lookup table — the
    finder is authoritative, a scraper is not — so `classify` is called with
    the ORIGINAL seniority/role_type before either is reassigned below.
    """
    result = classify(row.job_title, row.seniority, row.role_type)
    row.seniority = row.seniority if row.seniority in SENIORITY else result.seniority
    row.role_type = row.role_type if row.role_type in ROLE_TYPE else result.role_type
    row.target_level = row.target_level or target_level(row.job_title)
    row.slice, row.slice_flag = slice_for_row(row)
    return result


def target_level(title: str | None) -> str | None:
    """L1-L4 per the PM TAM Roles & Synonyms taxonomy — pure lookup, no model.

    Order matters twice: exclusions fire before the band keywords they would
    otherwise false-match ("owner relations" before "owner", "vice president"
    guarded inside the president pattern), and bands run L4→L1 so a compound
    title resolves to its highest band. Regional Manager is L2 by Luka's
    re-level (2026-09-03), Senior PM is L1 — both deliberate taxonomy calls.
    On the full 19k-person CRM this resolved 99.4% of titles with zero model
    calls; the tail goes unclassified (blank), never guessed.
    """
    if not title:
        return None
    t = " " + re.sub(r"[^a-z0-9 /&-]", " ", title.lower()) + " "

    def has(*pats: str) -> bool:
        return any(re.search(p, t) for p in pats)

    if has(r"executive assistant", r"assistant to the", r"\breceptionist\b"):
        return "L1"
    if has(r"owner relations", r"client (success|relations)"):
        return "L2"
    if has(r"owners? rep", r"owners? (design|construction)"):
        return "L3"
    if has(r"(business|hr|people|talent|client|channel|finance) partner",
           r"partner (success|manager|marketing)"):
        return "L2"
    if has(r"principal (engineer|architect|consultant|scientist|designer|analyst)"):
        return "L2"
    if has(r"\bowner\b", r"\bfounder\b", r"co[- ]?founder", r"\bco[- ]?owner\b",
           r"\bprincipal\b", r"managing (member|partner|broker|director)",
           r"\bpartner\b", r"designated broker", r"broker of record",
           r"broker[- ]in[- ]charge", r"qualifying broker", r"employing broker",
           r"\bceo\b", r"chief executive", r"(?<!vice )(?<!vice-)\bpresident\b",
           r"\bcoo\b", r"chief operating", r"head of operations", r"\bcfo\b",
           r"chief financial", r"\bc[tiomravdh]o\b", r"chairman", r"chair\b",
           r"\bchief \w+( \w+)? officer\b", r"chief of staff",
           r"property manager[- ]in[- ]charge"):
        return "L4"
    if has(r"vice president", r"\bsvp\b", r"\bevp\b", r"\bavp\b", r"\bvp\b",
           r"director", r"head of", r"general manager", r"branch manager",
           r"operations manager", r"\bcontroller\b", r"business development",
           r"growth manager", r"sales manager", r"marketing (director|manager)\b",
           r"general counsel"):
        return "L3"
    if has(r"regional", r"area manager", r"district manager", r"portfolio supervisor",
           r"leasing (manager|supervisor)", r"customer (service|care|experience)",
           r"call center", r"contact center", r"tenant relations", r"\bhr\b",
           r"human resources", r"people ops", r"systems? (administrator|manager|analyst)",
           r"technology manager", r"\bit manager\b", r"maintenance (supervisor|manager)",
           r"service manager", r"facilities manager", r"chief engineer",
           r"accounting (manager|supervisor)", r"senior manager", r"\bsupervisor\b"):
        return "L2"
    if has(r"leasing", r"property manager", r"community manager", r"association manager",
           r"residential pm", r"\bsenior pm\b", r"\blcam\b", r"portfolio cam",
           r"business manager", r"\bapm\b", r"pm assistant", r"property administrator",
           r"office manager", r"portfolio manager", r"coordinator", r"dispatcher",
           r"property accountant", r"staff accountant", r"trust accountant",
           r"portfolio accountant", r"\bagent\b", r"\bspecialist\b", r"\bassociate\b",
           r"\banalyst\b", r"\btechnician\b", r"\bassistant\b"):
        return "L1"
    return None
