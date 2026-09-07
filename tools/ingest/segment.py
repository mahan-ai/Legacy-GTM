"""
Segmentation and variable flattening — one definition, two callers.

**The segment key had drifted into two implementations** (Station 6's queue
preview and dispatch's sweep), which already disagreed: one carried
`employee_range`, the other didn't. Same concept, two answers. It lives here
now so a change lands in both places at once.

Everything in this module is **facts only**. Nothing decides whether a value
is good, in-ICP, or worth contacting — the Hive agent does that, reading
Notion. Attio's own `employee_range` bucket is passed through verbatim rather
than re-bucketed, for the same reason.
"""
from __future__ import annotations

from .attio import Attio

# Attio bookkeeping and relationship fields. They are either internal, huge,
# or a reference rather than a fact, and none of them belong in email copy.
_SKIP = {
    "record_id", "created_at", "created_by", "team", "associated_deals",
    "associated_workspaces", "campaign_enrollments", "signals", "company",
    "logo_url", "person_photo", "strongest_connection_user",
    "strongest_connection_strength_legacy", "avatar_url",
}
_SKIP_PREFIXES = ("first_", "last_", "next_")  # interaction timestamps


def _skip(slug: str) -> bool:
    return slug in _SKIP or slug.endswith("_interaction") or any(
        slug.startswith(p) and slug.endswith("interaction") for p in _SKIP_PREFIXES
    )


def _scalar(entries: list) -> str | None:
    """One Attio attribute -> a scalar Instantly will accept.

    Instantly's `custom_variables` takes string/number/boolean/null only — no
    objects, no arrays — so a multi-select becomes a comma list. Empty means
    the variable is simply not sent, never sent blank: an absent variable is a
    routing decision, an empty one is a broken sentence.
    """
    if not entries:
        return None
    parts: list[str] = []
    for e in entries:
        v = (
            e.get("value")
            if e.get("value") is not None
            else (e.get("option") or {}).get("title")
            or e.get("full_name")
            or e.get("domain")
            or e.get("email_address")
            or e.get("locality")
        )
        if isinstance(v, (dict, list)) or v is None or v == "":
            continue
        parts.append(str(v))
    return ", ".join(dict.fromkeys(parts)) or None


def flatten(person: dict | None, company: dict | None) -> dict[str, str]:
    """Every fact we hold, as Instantly `{{variables}}`.

    Person attributes keep their slug (`{{seniority}}`); company attributes are
    prefixed (`{{company_city}}`) because `name` and `city` exist on both and a
    silent collision would put the wrong value in an email.

    Deliberately not an allowlist. Code never learns which variables matter —
    write a new fact into Attio, reference it in copy, and it flows. That is
    the whole reason a new personalization idea needs no deploy.
    """
    out: dict[str, str] = {}
    for record, prefix in ((person, ""), (company, "company_")):
        if not record:
            continue
        for slug, entries in (record.get("values") or {}).items():
            if _skip(slug):
                continue
            value = _scalar(entries or [])
            if value:
                out[f"{prefix}{slug}"] = value
    return out


def key_and_facts(
    person: dict | None,
    company: dict | None,
    row=None,
) -> tuple[str, dict]:
    """The routing key plus the facts behind it.

    `row` is the ingest Row, used only as a fallback: during a **dry run** a
    brand-new person has no Attio record yet, so reading seniority off the
    record gives `no-seniority / no-role` for the entire file — the segment
    preview goes blank exactly when the list is new and you most want to see
    it. The classified values are already on the row, so use them.
    """
    def person_value(slug: str, row_attr: str):
        v = Attio.value(person, slug) if person else None
        return v or (getattr(row, row_attr, None) if row is not None else None)

    facts = {
        "niche": sorted(Attio.options(company, "niche")) if company else [],
        "sub_niche": sorted(Attio.options(company, "sub_niche")) if company else [],
        "employee_range": Attio.value(company, "employee_range") if company else None,
        "seniority": person_value("seniority", "seniority"),
        "role_type": person_value("role_type", "role_type"),
        "account_tier": Attio.value(company, "account_tier") if company else None,
        # Which outreach lane this person was hand-routed into (Podcast /
        # Mentorship / Content advice). Person-level judgment written by the
        # research pass; segments split on it so each lane maps to its own
        # campaigns. Absent = "no-track", the pre-existing default.
        "outreach_track": Attio.value(person, "outreach_track") if person else None,
    }
    key = " / ".join([
        "+".join(facts["niche"]) or "no-niche",
        "+".join(facts["sub_niche"]) or "no-sub",
        facts["employee_range"] or "no-size",
        facts["seniority"] or "no-seniority",
        facts["role_type"] or "no-role",
        facts["outreach_track"] or "no-track",
    ])
    return key, facts
