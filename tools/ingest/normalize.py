"""
Station 1 — Map + Clean.

Turns a source CSV row into canonical fields, then runs the 13 checks from
`tools/ingest/docs/ingest-flow.md`. Checks are one of two kinds:

  DENY    the row never reaches Attio. Nothing is written, so nothing has to be
          cleaned up later.
  MODIFY  the value is repaired in place and the row continues.

Every drop records a reason, because "2,000 in, 1,400 out" is only useful if you
can say where the other 600 went.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

# Mail we should never write to. A shared inbox is not a person, and outreach to
# one burns the domain for the person we actually wanted.
ROLE_LOCALPARTS = {
    "info", "sales", "admin", "support", "contact", "hello", "help", "office",
    "team", "marketing", "billing", "accounts", "accounting", "hr", "jobs",
    "careers", "noreply", "no-reply", "donotreply", "webmaster", "postmaster",
    "enquiries", "inquiries", "service", "customerservice", "mail", "general",
}

# A personal mailbox tells us nothing about a company, so we must not invent one
# from the domain — otherwise "gmail.com" becomes an account with 400 employees.
FREE_EMAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com",
    "icloud.com", "me.com", "mac.com", "live.com", "msn.com", "protonmail.com",
    "proton.me", "gmx.com", "yandex.com", "zoho.com", "mail.com", "comcast.net",
    "verizon.net", "sbcglobal.net", "att.net", "bellsouth.net", "cox.net",
}

NAME_PREFIXES = {"mr", "mrs", "ms", "miss", "dr", "prof", "sir", "rev"}
NAME_SUFFIXES = {
    "jr", "sr", "ii", "iii", "iv", "mba", "phd", "md", "cpa", "esq", "pmp",
    "cfa", "rn", "dds", "jd", "ma", "ms", "bs", "ba", "cfp", "crs", "gri", "abr",
}
# A finder "person" that is not one (bug sweep 2026-10-09 #11): website
# template text, a LinkedIn company page, two people in one record. Short and
# conservative on purpose: only words no person's name carries. "John Smith"
# is a real name and stays.
PLACEHOLDER_NAMES = {"john doe", "jane doe", "jane smith", "test user"}
NOT_A_PERSON_WORDS = {
    "undefined", "null", "apartments", "properties", "property", "management",
    "leasing", "realty", "homes", "rentals", "communities", "builders", "llc", "inc",
}
# Stripped for *matching* only — the legal name stays on the record.
COMPANY_SUFFIXES = {
    "inc", "llc", "ltd", "limited", "corp", "corporation", "co", "company",
    "lp", "llp", "plc", "gmbh", "pty", "pc", "pa", "group", "holdings",
}

# The finder's own vocabularies (01-crm-schema.md). Anything unrecognised
# becomes None, never written raw — Attio silently drops a non-option, and a
# dropped write is a worse failure mode than a blank field.
EMAIL_VERIFICATION = ("Verified", "Risky", "Invalid", "Unknown", "Catch-all")
CATCH_ALL = ("Yes", "No", "Unknown")
# The persona people search (2026-10-05). PERSONAS are the Attio select
# options created that day; FOUND_VIA is the closed token list of the
# `found_via` text field, in the order a merged value is written.
PERSONAS = ("C-suite", "Head of leasing", "Head of operations", "Leasing manager", "Leasing agent")
FOUND_VIA = ("linkedin", "website")

EMAIL_RE = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[a-z]{2,}$", re.I)
# At least one dot and a plausible TLD. A domain is a matching key, so a
# malformed one silently fails to match rather than failing loudly.
DOMAIN_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$", re.I)


@dataclass
class Row:
    """One canonical row on its way through the pipeline."""

    source_index: int
    raw: dict
    name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    linkedin: str | None = None
    job_title: str | None = None
    seniority: str | None = None
    role_type: str | None = None
    target_level: str | None = None  # L1-L4 per the TAM roles taxonomy
    company_name: str | None = None
    company_domain: str | None = None
    company_match_key: str | None = None
    niche_hint: str | None = None
    sub_niche_hint: str | None = None
    company_attrs: dict = field(default_factory=dict)
    # populated downstream
    person_record: dict | None = None
    company_record: dict | None = None
    review_reason: str | None = None
    domain_mismatch: tuple | None = None
    # Set when a non-profile LinkedIn URL was stripped off a row that survived
    # on its email — see the DENY check below. Ledger accounting reads this;
    # it never changes what gets written.
    linkedin_dropped: bool = False
    # The finder's own columns (tools/finder), carried onto the Row so
    # Stations 1 and 3 can learn them without a second source of truth.
    email_verification: str | None = None   # Verified | Risky | Invalid | Unknown | Catch-all
    # The lane, written by the research pass (05-personalize.md station 7),
    # not by any scraper. `enrich.slice_for_row` reads it to pick the
    # approach token — see enrich.OUTREACH_TRACK_TO_APPROACH.
    outreach_track: str | None = None
    slice: str | None = None                # 'function/level/approach', e.g. 'Leasing/L2/sales'
    slice_flag: str | None = None           # a FLAGS['enrich'] code, set by enrich_row
    bench: bool | None = None               # None = undecided; write.bench_decision decides
    bench_reason: str | None = None         # set by screen.py: a REASONS['screen'] code or 'no_verified_email'
    email_convention: str | None = None     # 'first.last', 'flast', ...
    catch_all: str | None = None            # 'Yes' | 'No' | 'Unknown'
    source_list: str | None = None
    # The persona people search (C1/C2, 2026-10-05).
    persona: str | None = None              # one of PERSONAS
    found_via: str | None = None            # 'linkedin', 'website' or 'linkedin, website'
    # True for a row from a name-identity source (sources.Mapping.name_identity):
    # full name + company domain is enough to identify the person, so the
    # resolver may match on it and write.py banks the row.
    name_match: bool = False
    # A finder bank row's own address printed on the firm's team page
    # (site_emails.py, 2026-10-08). Never an identity key: matching runs on
    # LinkedIn / name + domain exactly as without it. write.py banks it as
    # `email_verification = Unknown` on a record that holds no email.
    site_email: str | None = None
    site_email_outcome: str | None = None   # 'written' or why not (write.py)

    @property
    def is_company_only(self) -> bool:
        """No identifiable person — the row describes a company and nothing else."""
        return not (self.email or self.linkedin
                    or (self.name_match and self.name and self.company_domain))

    @property
    def ledger_id(self) -> str:
        """The identity the ledger tracks this row by across every station —
        stable for the row's whole life in this run, independent of any
        Attio record id it may or may not get later."""
        return f'row:{self.source_index}'


@dataclass
class Dropped:
    source_index: int
    reason: str
    detail: str = ""


# ------------------------------------------------------------------ modifiers


def clean_email(raw: str | None) -> str | None:
    if not raw:
        return None
    e = raw.strip().lower()
    # Some sources ship several addresses in one cell; the first is the primary.
    for sep in (",", ";", " "):
        if sep in e:
            e = e.split(sep)[0].strip()
    return e or None


def clean_linkedin(raw: str | None) -> str | None:
    """Canonical form: `https://www.linkedin.com/in/slug` — lowercase, no query
    string, no trailing slash. One exception to the lowercase: a member id.

    The `www.` is kept deliberately. Every one of the 277 LinkedIn URLs sampled
    from Attio is stored `https://www.`, and the resolver matches on the
    string (case-insensitively, see `linkedin_match_key`). Canonicalising to a
    bare host would mean no scraped row ever matches an existing person by
    LinkedIn — the cascade silently degrades to email-only, which is precisely
    the single-key fragility that duplicated Victor Valenzuela. Match the data
    that exists; don't impose a tidier format on it.

    **A member id keeps its case** (`/in/ACwAAAjK4lMB...`, `/in/ACoAA...`).
    It is case-sensitive: lowercased, LinkedIn, Apify and Unipile all reject
    it. Lowercasing it here put unreadable ids on Attio people, and on
    2026-10-09 94 of 114 no-email L4/L3 people came back from the presence
    read as scraper errors, which cut LinkedIn supply to nearly zero. A public
    slug (`/in/jane-doe`) is case-insensitive and stays lowercase.
    """
    if not raw:
        return None
    u = raw.strip()
    if not u:
        return None
    low = u.lower()
    if low.startswith("//"):
        u = "https:" + u
    elif not low.startswith(("http://", "https://")):
        u = "https://" + u
    parts = urlsplit(u)
    host = parts.netloc.lower()
    if not host.replace("www.", "").endswith("linkedin.com"):
        return None
    path = parts.path.rstrip("/")
    if not path:
        return None
    # Country subdomains (uk.linkedin.com, de.linkedin.com) address the same
    # profile; fold them so one person isn't two records.
    return f"https://www.linkedin.com{_linkedin_path(path)}"


# A LinkedIn member id (the URN form Sales Navigator and the finder's Short
# mode return) starts `ACwAA` or `ACoAA`. Matched case-insensitively, so an
# id that was already lowercased is still recognised as one.
_MEMBER_ID = re.compile(r"^ac[wo]aa", re.IGNORECASE)


def _linkedin_path(path: str) -> str:
    """The path lowercased, except a member id after `/in/`, kept as given."""
    low = path.lower()
    if low.startswith("/in/"):
        segment = path[4:].split("/", 1)[0]
        if _MEMBER_ID.match(segment):
            return "/in/" + segment + low[4 + len(segment):]
    return low


def linkedin_match_key(url: str | None) -> str | None:
    """The key two LinkedIn URLs are compared or indexed on: trimmed and
    lowercased. Never what gets stored or sent (a member id must keep its
    case there, see `clean_linkedin`). Attio stores both spellings of a
    member id today, the lowercased ones from before 2026-10-09, so any
    match on the stored value has to ignore case."""
    if not url:
        return None
    return url.strip().lower() or None


def linkedin_variants(url: str | None) -> list[str]:
    """Forms to try when resolving, most likely first.

    Records predating any canonicalisation may carry the http:// or bare-host
    spelling, so a lookup tries the alternates before concluding the person is
    new. Costs at most a few extra reads and prevents a duplicate.
    """
    if not url:
        return []
    path = urlsplit(url).path
    return [
        url,
        f"http://www.linkedin.com{path}",
        f"https://linkedin.com{path}",
        f"https://www.linkedin.com{path}/",
    ]


def clean_domain(raw: str | None) -> str | None:
    """Bare registrable host: no protocol, no www, no path, no port.

    Returns None for anything that can't be a real domain. This matters more
    than it looks: the domain is a *matching key*, so a malformed one doesn't
    just store badly, it silently fails to match and the company is created
    again. The real Ample Leads file contains `cgpincrecom` — a dot lost
    somewhere upstream — which would otherwise have become its own account.
    """
    if not raw:
        return None
    d = raw.strip().lower()
    if not d:
        return None
    if "@" in d:  # somebody put an email in the website column
        d = d.split("@", 1)[1]
    if "//" not in d:
        d = "//" + d
    host = urlsplit(d).netloc or urlsplit(d).path
    host = host.split("/")[0].split("?")[0].split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    if not host or not DOMAIN_RE.match(host):
        return None
    return host


def _match_option(raw: str | None, options: tuple[str, ...]) -> str | None:
    """Case/space/dash-insensitive match against a closed option list.
    'catch all', 'catch-all', 'catchall' all resolve to the option
    'Catch-all' because they collapse to the same key once separators are
    stripped. Anything that doesn't collapse onto a known option is None."""
    if not raw:
        return None
    key = re.sub(r"[\s_-]+", "", raw.strip().lower())
    if not key:
        return None
    for option in options:
        if re.sub(r"[\s_-]+", "", option.lower()) == key:
            return option
    return None


def clean_email_verification(raw: str | None) -> str | None:
    return _match_option(raw, EMAIL_VERIFICATION)


def clean_catch_all(raw: str | None) -> str | None:
    return _match_option(raw, CATCH_ALL)


def clean_persona(raw: str | None) -> str | None:
    """An unknown label is None, never written raw: Attio drops a non-option
    silently."""
    return _match_option(raw, PERSONAS)


def _found_via_tokens(raw: str | None) -> list[str]:
    return [t.strip().lower() for t in (raw or "").split(",") if t.strip()]


def clean_found_via(raw: str | None) -> str | None:
    """'website,LinkedIn' -> 'linkedin, website'. Known tokens only, de-duped,
    in FOUND_VIA order, so the same set always reads the same way."""
    tokens = set(_found_via_tokens(raw))
    out = [t for t in FOUND_VIA if t in tokens]
    return ", ".join(out) or None


def merge_found_via(existing: str | None, new: str | None) -> str | None:
    """Union of two found_via values. Known tokens first in FOUND_VIA order,
    then any unknown token already on the record, in its original order — a
    source someone wrote by hand is never lost to a re-run."""
    old = _found_via_tokens(existing)
    tokens = set(old) | set(_found_via_tokens(new))
    known = [t for t in FOUND_VIA if t in tokens]
    unknown = list(dict.fromkeys(t for t in old if t not in FOUND_VIA))
    return ", ".join(known + unknown) or None


def clean_flag(raw) -> bool | None:
    """'true'/'t'/'yes'/'y'/'1' -> True, the false-shaped equivalents -> False,
    blank/None/anything else unrecognised -> None. Never raises — a stray
    value in a checkbox-shaped column should leave the field undecided, not
    break the row."""
    if raw is None:
        return None
    s = str(raw).strip().lower()
    if not s:
        return None
    if s in ("true", "t", "yes", "y", "1"):
        return True
    if s in ("false", "f", "no", "n", "0"):
        return False
    return None


def email_convention(first: str | None, last: str | None, email: str | None) -> str | None:
    """Pure. The learned pattern behind an address, so the finder never has to
    re-learn it (01-crm-schema.md). Requires both names and a local-part;
    returns the first pattern that matches the local-part exactly, in this
    fixed order, or None."""
    if not first or not last or not email:
        return None
    f = first.strip().lower()
    l = last.strip().lower()
    if not f or not l:
        return None
    local = email.split("@", 1)[0].strip().lower()
    if not local:
        return None
    fi, li = f[0], l[0]
    patterns = (
        ("first.last", f"{f}.{l}"),
        ("first_last", f"{f}_{l}"),
        ("firstlast", f"{f}{l}"),
        ("f.last", f"{fi}.{l}"),
        ("flast", f"{fi}{l}"),
        ("first.l", f"{f}.{li}"),
        ("firstl", f"{f}{li}"),
        ("first", f),
        ("last", l),
    )
    for name, pattern in patterns:
        if local == pattern:
            return name
    return None


def clean_person_name(raw: str | None) -> tuple[str | None, str | None, str | None]:
    """Returns (full, first, last). Fixes ALL CAPS, strips titles and suffixes."""
    if not raw:
        return None, None, None
    text = re.sub(r"\s+", " ", raw.strip())
    if not text:
        return None, None, None
    # ALL CAPS and all-lowercase both come out of scrapers; title-case them.
    # Mixed case is left alone so "McDonald" and "van der Berg" survive.
    if text.isupper() or text.islower():
        text = text.title()
    tokens = [t for t in text.split(" ") if t]
    keep = []
    for i, tok in enumerate(tokens):
        bare = tok.strip(".,").lower()
        if i == 0 and bare in NAME_PREFIXES:
            continue
        if bare in NAME_SUFFIXES:
            continue
        keep.append(tok.strip(","))
    if not keep:
        return None, None, None
    full = " ".join(keep)
    return full, keep[0], (keep[-1] if len(keep) > 1 else None)


def not_a_person(name: str | None) -> bool:
    """True for a name that is not one person: a placeholder ("John Doe",
    "undefined"), two people ("Michael Fogarty and Sandra Wilkinson"), or a
    company / property / role page ("Creekside Apartments", "Leasing
    Parkside", "The BradfordLP"). Shared by `normalize` and preflight."""
    lower = " ".join((name or "").lower().split())
    tokens = [t.strip(".,") for t in lower.split()]
    return bool(tokens) and (
        lower in PLACEHOLDER_NAMES
        or " and " in lower or "&" in lower
        or tokens[0] == "the"
        or any(t in NOT_A_PERSON_WORDS for t in tokens))


def _letters(word: str) -> int:
    return sum(ch.isalpha() for ch in word)


def _given_after_initials(words: list[str], *, surname_last: bool) -> str:
    """The first word of 2+ letters after the leading initials ("C",
    "P."); '' when there is none. With `surname_last` the final word is the
    surname and is never returned ("J Smith" gives '')."""
    i = 0
    while i < len(words) and _letters(words[i]) < 2:
        i += 1
    rest = words[i:-1] if surname_last else words[i:]
    return rest[0] if rest else ''


def greeting_first_name(name_entry: dict | None) -> str:
    """The first name to greet a person by, from their Attio `name` entry
    ({first_name, last_name, full_name}). The ONE rule for every greeting:
    dispatch's lead payload (email and LinkedIn, so review and the LinkedIn
    render too) and the planner's `fill.first_name`.

    - A normal first name is returned as stored ("Mia").
    - A whole name stored in first_name with no last_name ("Jim Miller"):
      its first word (bug sweep 2026-10-09 #19).
    - A leading initial ("C", "P.") uses the next real word, from
      first_name ("C David" -> "David") or else full_name ("C David Barton"
      -> "David"), never the surname. "Hi C," went out to C David Barton
      (test batch 2026-10-10).
    - No first_name: the first word of full_name (the planner's old rule).
    - '' when no name of 2+ letters is left ("J", "J Smith"): the caller
      holds the person rather than greet an initial."""
    entry = name_entry or {}
    first = str(entry.get('first_name') or '').strip()
    last = str(entry.get('last_name') or '').strip()
    full_words = str(entry.get('full_name') or '').split()
    words = first.split()
    if not words:
        if full_words and _letters(full_words[0]) >= 2:
            return full_words[0]
        return _given_after_initials(full_words, surname_last=True)
    if _letters(words[0]) >= 2:
        if len(words) > 1 and not last:
            return words[0]
        return first
    # A blank last_name means first_name holds the whole name, surname last.
    return (_given_after_initials(words, surname_last=not last)
            or _given_after_initials(full_words, surname_last=True))


def clean_job_title(raw: str | None) -> str | None:
    if not raw:
        return None
    t = re.sub(r"\s+", " ", raw.strip())
    # "VP Operations at Acme Corp" -> "VP Operations"
    t = re.split(r"\s+(?:at|@|\|)\s+", t, maxsplit=1)[0]
    return t.strip(" -|,") or None


def company_match_key(name: str | None) -> str | None:
    """Normalized company name for matching only. Never written to a record."""
    if not name:
        return None
    t = re.sub(r"[^a-z0-9 ]+", " ", name.lower())
    tokens = [w for w in t.split() if w and w not in COMPANY_SUFFIXES]
    return " ".join(tokens) or None


# --------------------------------------------------------------------- checks


def _is_profile_url(url: str) -> bool:
    """Only /in/ profiles. Company pages and legacy /pub/ links are not people."""
    path = urlsplit(url).path
    return path.startswith("/in/") and len(path) > len("/in/")


def normalize(raw_rows: list[dict], mapping) -> tuple[list[Row], list[Dropped]]:
    """Map + clean a whole file. Returns (kept, dropped)."""
    kept: list[Row] = []
    dropped: list[Dropped] = []
    seen_email: dict[str, int] = {}
    seen_linkedin: dict[str, int] = {}
    # Name-identity sources only: (normalised full name, company domain) of
    # every KEPT row, so a second row for the same person folds into the first.
    name_rows = getattr(mapping, "name_identity", False)
    seen_name: dict[tuple[str, str], Row] = {}

    for i, raw in enumerate(raw_rows):
        row = mapping.to_row(i, raw)

        # -- MODIFY ---------------------------------------------------------
        row.email = clean_email(row.email)
        row.linkedin = clean_linkedin(row.linkedin)
        row.name, row.first_name, row.last_name = clean_person_name(row.name)
        row.job_title = clean_job_title(row.job_title)
        row.company_domain = clean_domain(row.company_domain)
        row.email_verification = clean_email_verification(row.email_verification)
        row.catch_all = clean_catch_all(row.catch_all)
        row.bench = clean_flag(row.bench) if isinstance(row.bench, str) else row.bench
        if row.slice:
            row.slice = row.slice.strip() or None
        if row.outreach_track:
            row.outreach_track = row.outreach_track.strip() or None
        if name_rows:
            row.persona = clean_persona(row.persona)
            row.found_via = clean_found_via(row.found_via)
            row.name_match = True

        # -- DENY: email must be well-formed if present ----------------------
        if row.email and not EMAIL_RE.match(row.email):
            dropped.append(Dropped(i, "email_malformed", row.email))
            continue

        local, _, email_domain = (row.email or "").partition("@")

        # -- DENY: role accounts --------------------------------------------
        if row.email and local.split("+")[0] in ROLE_LOCALPARTS:
            dropped.append(Dropped(i, "role_account", row.email))
            continue

        # -- DENY: LinkedIn present but not a person profile -----------------
        # THE BUG THE LAW EXPOSED: this used to append to `dropped` AND keep
        # the row when it had an email, so the same row counted in both
        # buckets and len(kept) + len(dropped) != len(rows). The row is only
        # really dropped when there's nothing else to identify it by; with an
        # email it survives, just without the bad LinkedIn URL.
        if row.linkedin and not _is_profile_url(row.linkedin):
            if not row.email:
                dropped.append(Dropped(i, "linkedin_not_profile", row.linkedin))
                continue
            row.linkedin = None
            row.linkedin_dropped = True

        # -- MODIFY: derive domain from email when the source gave none ------
        free_provider = email_domain in FREE_EMAIL_DOMAINS
        if not row.company_domain and email_domain and not free_provider:
            row.company_domain = email_domain
        # A personal mailbox is not evidence of a company. Better a person with
        # no company than 400 people hanging off "gmail.com".
        if free_provider and row.company_domain in FREE_EMAIL_DOMAINS:
            row.company_domain = None

        # -- MODIFY: derive what the finder's CSV doesn't carry yet -----------
        # Derived only when the row didn't already carry a value — the account
        # must learn the pattern once so the finder never re-learns it
        # (01-crm-schema.md). A row whose email_verification was unrecognised
        # still flows through unchanged here; this is a MODIFY, never a DENY.
        if not row.catch_all:
            if row.email_verification == "Catch-all":
                row.catch_all = "Yes"
            elif row.email_verification == "Verified":
                row.catch_all = "No"
        if not row.email_convention:
            row.email_convention = email_convention(row.first_name, row.last_name, row.email)

        row.company_match_key = company_match_key(row.company_name)

        # -- DENY: not enough to identify anyone -----------------------------
        # A company-only row is legitimate; a row with neither a person key nor
        # a company is not. A name-identity source has no company-only rows:
        # its person with no email and no LinkedIn is identified by full name
        # + company domain, so both must be present.
        if not (row.email or row.linkedin):
            if name_rows:
                if not row.name:
                    dropped.append(Dropped(i, "missing_name"))
                    continue
                if not row.company_domain:
                    dropped.append(Dropped(i, "no_identifiers", "name without a company domain"))
                    continue
            elif not (row.company_domain or row.company_name):
                dropped.append(Dropped(i, "no_identifiers"))
                continue
        elif not row.name:
            dropped.append(Dropped(i, "missing_name"))
            continue

        # -- DENY: a finder name that is not a person (bug sweep #11) ---------
        if name_rows and not_a_person(row.name):
            dropped.append(Dropped(i, "not_a_person", row.name))
            continue

        # -- DENY: same person twice in one file ------------------------------
        dupe_of = None
        if row.email and row.email in seen_email:
            dupe_of = seen_email[row.email]
        elif row.linkedin and linkedin_match_key(row.linkedin) in seen_linkedin:
            dupe_of = seen_linkedin[linkedin_match_key(row.linkedin)]
        if dupe_of is not None:
            dropped.append(Dropped(i, "in_batch_duplicate", f"row {dupe_of}"))
            continue

        # -- DENY: same person twice by name + domain (name-identity only) -----
        # Pass 1 resolves the whole batch before pass 2 writes, so an in-batch
        # duplicate that reaches the resolver would be created twice. Two rows
        # with different LinkedIn URLs are two people who share a name, and so
        # are two rows with different emails (email is an identity). A name
        # with no domain is not an identity, so it never folds. The row that
        # carries an email always survives a fold, so no address is lost.
        if name_rows and row.company_domain:
            key = (" ".join(row.name.lower().split()), row.company_domain)
            earlier = seen_name.get(key)
            if earlier is not None and not (
                    (row.linkedin and earlier.linkedin
                     and linkedin_match_key(row.linkedin) != linkedin_match_key(earlier.linkedin))
                    or (row.email and earlier.email)):
                keep, drop = (row, earlier) if row.email else (earlier, row)
                if drop.linkedin and not keep.linkedin:
                    keep.linkedin = drop.linkedin
                keep.found_via = merge_found_via(keep.found_via, drop.found_via)
                dropped.append(Dropped(drop.source_index, "in_batch_duplicate",
                                       f"row {keep.source_index}"))
                if drop is row:
                    if keep.linkedin:
                        seen_linkedin[linkedin_match_key(keep.linkedin)] = keep.source_index
                    continue
                # The email row replaces the earlier one in the batch.
                kept.remove(earlier)
                seen_name[key] = row
            seen_name.setdefault(key, row)

        if row.email:
            seen_email[row.email] = i
        if row.linkedin:
            seen_linkedin[linkedin_match_key(row.linkedin)] = i

        kept.append(row)

    return kept, dropped
