"""
Station 2 — Match.

One resolver, two callers: the bulk CSV path and the event path (Instantly and
Smartlead webhooks). If these ever diverge into two implementations they will
drift, and the drift shows up as duplicate people nobody notices for months.

**People resolve in cascade order, first hit wins:**

  1. LinkedIn URL   most reliable key on scraped leads
  2. Email          catches people already known from email campaigns
  3. Name + domain  fuzzy — never auto-merges, always goes to review. One
                    exception: a name-identity row with no email (a finder
                    persona row) matches the one person of that name at that
                    company; it carries no other key that could conflict

The order was paid for. Victor Valenzuela already existed under his email with
no LinkedIn URL on the record; a LinkedIn-only match created a duplicate, and
cleaning it up meant repointing five activity rows, merging status by hand, and
deleting the copy. A single-key resolver corrupts quietly.

**Companies resolve in two tiers:**

  1. Domain            exact
  2. The matched person's existing employer

Tier 2 was not in the original design, which assumed "the domain is the unique
key". It isn't. Re-running an already-ingested list, 336 companies looked new
purely because the scraper reported a different domain than the record holds —
Ashford Hospitality Trust as `ahtreit.com` against a stored `ashfordinc.com`.
Creating on a domain miss alone would have produced 336 duplicate accounts.

A confidently matched person's employer is better evidence than a scraped domain
string. The mismatched domain is recorded for review rather than merged in: a
franchise office and its national brand are genuinely different accounts, and
the CSV cannot tell us which case this is.

**Conflict is not a match.** If LinkedIn points at person A and email at person
B, we have two different people and no way to know which the row describes.
That goes to review. Guessing here merges two real humans into one record, which
is materially worse than doing nothing.
"""
from __future__ import annotations

from dataclasses import dataclass

from .attio import Attio
from .normalize import _MEMBER_ID, company_match_key, linkedin_match_key, linkedin_variants

PEOPLE = "people"
COMPANIES = "companies"

# Below this many rows, resolving row by row with live queries beats reading
# the whole CRM up front (~21k companies + ~38k people, three to four minutes).
# Above it, the index pays for itself. One constant, so the break-even can be
# moved as the CRM grows or the measured latency changes.
PRELOAD_THRESHOLD = 200


def should_preload(n_rows: int) -> bool:
    return n_rows >= PRELOAD_THRESHOLD


@dataclass
class Resolution:
    record: dict | None = None
    matched_by: str | None = None       # linkedin | email | name_company | name_domain | domain
    needs_review: bool = False
    reason: str | None = None

    @property
    def matched(self) -> bool:
        return self.record is not None and not self.needs_review


class Resolver:
    """Caches lookups for the life of one batch.

    A 2,000-row file typically carries only a few hundred distinct companies, so
    without a cache we'd issue thousands of identical domain queries and spend
    the run waiting on the rate limiter.
    """

    def __init__(self, attio: Attio) -> None:
        self.attio = attio
        self._by_linkedin: dict[str, dict | None] = {}
        self._by_email: dict[str, dict | None] = {}
        self._by_domain: dict[str, dict | None] = {}
        self._people_by_key: dict[str, list[dict]] | None = None
        self._name_hits: dict[str, list[dict]] = {}     # live fuzzy tier, misses included
        self._variants_tried: set[str] = set()
        # record id -> the LinkedIn of the row that name-matched it in this
        # batch (None when that row had none). See the name + company tier.
        self._name_claims: dict[str, str | None] = {}
        self.preloaded = False
        self._by_id: dict[str, dict] | None = None
        self.stats: dict[str, int] = {}

    def _tick(self, key: str) -> None:
        self.stats[key] = self.stats.get(key, 0) + 1

    # --------------------------------------------------------------- preload

    def preload(self, progress=None) -> None:
        """Index every person and company up front, for bulk runs.

        Per-row lookups cost three sequential round trips — company domain,
        LinkedIn, email — at roughly a second each. That's 3.2s a row, so a
        2,000-row file takes about 106 minutes, essentially all of it waiting.

        Reading both objects once costs ~85 paged calls (~90s) and makes every
        subsequent lookup a dict hit. Same trade the screener makes with
        enrollments.

        Deliberately NOT called by the event path: a webhook resolving one
        person should query for that person, not read the whole CRM.
        """
        if progress:
            progress("indexing companies")
        # Every company goes in the id index, not just the ones with a domain:
        # `company_of` has to find a person's employer either way, and a
        # domain-only index made the preloaded path miss what the live path
        # fetches (same row, duplicate company at 200+ rows).
        self._by_id = {}
        for record in self.attio.query(COMPANIES):
            self._by_id[Attio.record_id(record)] = record
            for entry in (record.get("values") or {}).get("domains") or []:
                domain = entry.get("domain")
                if domain:
                    self._by_domain.setdefault(domain.lower(), record)

        if progress:
            progress("indexing people")
        for record in self.attio.query(PEOPLE):
            url = linkedin_match_key(Attio.value(record, "linkedin"))
            if url:
                self._by_linkedin.setdefault(url, record)
            for entry in (record.get("values") or {}).get("email_addresses") or []:
                email = entry.get("email_address")
                if email:
                    self._by_email.setdefault(email.strip().lower(), record)
            key = self._name_key(Attio.value(record, "name"))
            if key:
                if self._people_by_key is None:
                    self._people_by_key = {}
                self._people_by_key.setdefault(key, []).append(record)

        self.preloaded = True
        if progress:
            progress(
                f"indexed {len(self._by_domain)} domains, "
                f"{len(self._by_email)} emails, {len(self._by_linkedin)} linkedin urls"
            )

    # ------------------------------------------------------------- companies

    def company(self, domain: str | None, name: str | None = None) -> Resolution:
        if not domain:
            # Without a domain we have no unique key. Matching a company on name
            # alone merges "Summit Properties" in Denver with the unrelated one
            # in Tampa, so we decline and let the caller create or review.
            return Resolution(needs_review=bool(name), reason="company_no_domain")
        if domain not in self._by_domain and not self.preloaded:
            self._by_domain[domain] = self.attio.resolve_by(COMPANIES, "domains", domain)
        record = self._by_domain.get(domain)
        self._tick("company_matched" if record else "company_new")
        return Resolution(record=record, matched_by="domain" if record else None)

    def company_of(self, person: dict | None) -> dict | None:
        """The company a person is already linked to, if any.

        Preloaded, it is a hit on the full company index (every company, with
        or without a domain); live, the single record is fetched. Same answer
        either way, which `resolve_row`'s tier 2 depends on.
        """
        if not person:
            return None
        links = (person.get("values") or {}).get("company") or []
        if not links:
            return None
        target = links[0].get("target_record_id")
        if not target:
            return None
        if self._by_id is None:
            self._by_id = {
                Attio.record_id(r): r for r in self._by_domain.values() if r
            }
        if target in self._by_id:
            return self._by_id[target]
        if self.preloaded:
            # The index holds every company, so an absent id no longer exists.
            return None
        found = self.attio._request("GET", f"/objects/companies/records/{target}")
        record = found.get("data") if found else None
        if record:
            self._by_id[target] = record
        return record

    def remember_company(self, domain: str | None, record: dict | None) -> None:
        """Seed the cache after a create, so later rows in the same file reuse it
        instead of creating the company a second time."""
        if domain and record:
            self._by_domain[domain] = record

    # ---------------------------------------------------------------- people

    def person(
        self,
        linkedin: str | None = None,
        email: str | None = None,
        name: str | None = None,
        company_domain: str | None = None,
        name_match: bool = False,
        title: str | None = None,
    ) -> Resolution:
        # Canonical spelling first. Every LinkedIn URL sampled from Attio uses
        # it, so this is one call on the overwhelming majority of rows.
        by_linkedin = self._person_by_linkedin(linkedin) if linkedin else None
        by_email = self._person_by_email(email) if email else None

        # Only when BOTH keys miss is it worth probing historical URL spellings.
        # Doing it eagerly cost four sequential round trips per row — ~0.5s each,
        # which turned a 2,000-row file into hours. Here it runs on the handful
        # of rows that would otherwise be created as duplicates.
        if linkedin and not by_linkedin and not by_email:
            by_linkedin = self._person_by_linkedin(linkedin, try_variants=True)

        # Both keys hit, different records: two real people, no way to tell which
        # this row is. Never merge.
        if by_linkedin and by_email:
            if Attio.record_id(by_linkedin) != Attio.record_id(by_email):
                self._tick("conflict")
                return Resolution(
                    record=by_linkedin,
                    needs_review=True,
                    reason=(
                        f"linkedin matches {Attio.record_id(by_linkedin)} but "
                        f"email matches {Attio.record_id(by_email)}"
                    ),
                )
            self._tick("matched_linkedin")
            return Resolution(record=by_linkedin, matched_by="linkedin")

        if by_linkedin:
            self._tick("matched_linkedin")
            return Resolution(record=by_linkedin, matched_by="linkedin")
        if by_email:
            self._tick("matched_email")
            return Resolution(record=by_email, matched_by="email")

        # Name + company tier, for a name-identity row with no email (a
        # persona row read off a team page). The row carries no other key
        # that could conflict, so exactly one person of that name at that
        # company is a confident match. Two or more is two real people.
        #
        # The whole batch is resolved before anything is written, so the
        # stored record still shows no LinkedIn when a second row of the same
        # name claims it. A second claimant whose LinkedIn differs from the
        # first one's is a second real person: it goes to review, or pass 2
        # would write both people onto one record.
        if name_match and not email and name and company_domain:
            at_company, fallback = self._name_domain_candidates(name, company_domain)
            if len(at_company) == 1 and self._linkedin_compatible(at_company[0], linkedin):
                rid = Attio.record_id(at_company[0])
                earlier = self._name_claims.get(rid)
                if earlier and linkedin and not self._same_profile(earlier, linkedin):
                    self._tick("review_name_domain")
                    return Resolution(
                        record=at_company[0],
                        needs_review=True,
                        matched_by="name_domain",
                        reason=f"{rid} already name-matched in this batch to {earlier}",
                    )
                self._name_claims[rid] = earlier or linkedin
                self._tick("matched_name_company")
                return Resolution(record=at_company[0], matched_by="name_company")
            if len(at_company) > 1:
                self._tick("review_name_domain")
                return Resolution(
                    record=at_company[0],
                    needs_review=True,
                    matched_by="name_domain",
                    reason=f"{len(at_company)} people named {name} at {company_domain}",
                )
            # Nobody of the name at this company; the one person of the name
            # is elsewhere in the CRM. A different (or blank) job title says a
            # stranger who shares the name: create the row's person. The same
            # title keeps the review below (often the same person filed under
            # a duplicate company record). Bug sweep 2026-10-09 #5.
            if not at_company and fallback and not self._same_title(fallback, title):
                self._tick("person_new")
                return Resolution()

        # Fuzzy tier. A name plus a company domain is suggestive, not conclusive
        # — two people at one company can share a name. Surfaced for review,
        # never merged automatically.
        if name and company_domain:
            candidate = self._person_by_name_domain(name, company_domain)
            if candidate:
                self._tick("review_name_domain")
                return Resolution(
                    record=candidate,
                    needs_review=True,
                    matched_by="name_domain",
                    reason=f"name+domain only; no linkedin/email match on {Attio.record_id(candidate)}",
                )

        self._tick("person_new")
        return Resolution()

    def remember_person(
        self, linkedin: str | None, email: str | None, record: dict | None
    ) -> None:
        if not record:
            return
        if linkedin:
            self._by_linkedin[linkedin_match_key(linkedin)] = record
        if email:
            self._by_email[email] = record

    # ------------------------------------------------------------- internals

    def _person_by_linkedin(self, url: str, try_variants: bool = False) -> dict | None:
        """Look up by LinkedIn URL.

        An unmatched LinkedIn URL never fails loudly — it falls through to email,
        and if email is also absent we create a duplicate. So the variant probe
        exists, but it is opt-in (see `person()`) because it costs extra round
        trips on every row that uses it.

        **Case-insensitive** on both paths, because Attio holds both spellings
        of a member id (`ACwAA...` as LinkedIn gives it, and `acwaa...` from
        before `clean_linkedin` kept its case). The index and the cache are
        keyed by `linkedin_match_key`; the live query sends the URL as given,
        and Attio's `linkedin` filter already ignores case (shorthand, `$eq`
        and `$contains` all matched an all-uppercase spelling of a stored
        id, checked live 2026-10-09).
        """
        key = linkedin_match_key(url)
        _MISS = object()
        cached = self._by_linkedin.get(key, _MISS)
        # A cached *miss* still counts as cached — `.get(url) is None` would
        # re-query every unmatched URL forever. Only re-look when we're being
        # asked to widen the search and haven't already done so.
        if cached is not _MISS and not (try_variants and key not in self._variants_tried):
            return cached
        # A preloaded index is complete: a key that isn't in it doesn't exist.
        if self.preloaded and not try_variants:
            return None

        if self.preloaded:
            # The index holds every stored LinkedIn URL, so variant probing is a
            # dict walk, not an API call. Querying Attio here cost 4-6 live
            # round trips per unmatched row — on an all-new file that was every
            # row, and rate-limit backoff made it ~6s each (2026-09-02).
            self._variants_tried.add(key)
            found = None
            for variant in linkedin_variants(url):
                found = self._by_linkedin.get(linkedin_match_key(variant))
                if found:
                    self._tick("matched_linkedin_variant")
                    break
            self._by_linkedin[key] = found
            return found

        candidates = [url]
        if try_variants:
            self._variants_tried.add(key)
            # The canonical spelling was already asked for on the first pass
            # (that miss is what brought us here), so don't ask it again.
            candidates = [v for v in linkedin_variants(url)
                          if not (v == url and key in self._by_linkedin)]

        found = None
        for variant in candidates:
            found = self.attio.resolve_by(PEOPLE, "linkedin", variant)
            if found:
                if variant != url:
                    self._tick("matched_linkedin_variant")
                break
        self._by_linkedin[key] = found
        return found

    def _person_by_email(self, email: str) -> dict | None:
        if email not in self._by_email:
            if self.preloaded:
                return None
            self._by_email[email] = self.attio.resolve_by(PEOPLE, "email_addresses", email)
        return self._by_email[email]

    def _person_by_name_domain(self, name: str, domain: str) -> dict | None:
        """Fuzzy tier: the first candidate at the company, else the
        single-anywhere fallback."""
        at_company, fallback = self._name_domain_candidates(name, domain)
        return at_company[0] if at_company else fallback

    def _name_domain_candidates(self, name: str, domain: str) -> tuple[list[dict], dict | None]:
        """(every person with this exact name key linked to the company cached
        for `domain`, the single person with this name anywhere or None).

        Preloaded, it is a dict hit on the name index. Live, it is one
        `$contains` query per distinct name (misses cached too), then the
        same exact-key filter in memory, so both paths see the same
        candidates. A full read of people here would make a 10-row file pay
        for 38k."""
        key = self._name_key(name) or ""
        if self.preloaded:
            candidates = (self._people_by_key or {}).get(key, [])
        else:
            if key not in self._name_hits:
                found = (self.attio.query(PEOPLE, {"name": {"full_name": {"$contains": key}}},
                                          limit=100)
                         if key else [])
                self._name_hits[key] = [r for r in found
                                        if self._name_key(Attio.value(r, "name")) == key]
            candidates = self._name_hits[key]
        cached = self._by_domain.get(domain)
        company_id = Attio.record_id(cached) if cached else None
        at_company = [
            record for record in candidates
            if company_id and any(link.get("target_record_id") == company_id
                                  for link in (record.get("values") or {}).get("company") or [])
        ]
        # Exactly one person with this name anywhere is a weak but usable signal;
        # more than one and we genuinely cannot tell them apart.
        fallback = candidates[0] if len(candidates) == 1 else None
        return at_company, fallback

    @staticmethod
    def _same_profile(a: str, b: str) -> bool:
        """`linkedin_variants` spells out the alternates of a canonical URL,
        so either side may be the canonical one."""
        a, b = a.strip().lower(), b.strip().lower()
        return (a in {v.lower() for v in linkedin_variants(b)}
                or b in {v.lower() for v in linkedin_variants(a)})

    @classmethod
    def _linkedin_compatible(cls, record: dict, linkedin: str | None) -> bool:
        """A name match is safe unless both sides carry a LinkedIn URL and they
        name different profiles. A member id (`/in/ACwAA...`) against a public
        slug can't be told apart from the strings: compatible."""
        stored = Attio.value(record, "linkedin")
        if not linkedin or not stored:
            return True
        if cls._is_member_id(stored) != cls._is_member_id(linkedin):
            return True
        return cls._same_profile(stored, linkedin)

    @staticmethod
    def _is_member_id(url: str) -> bool:
        return bool(_MEMBER_ID.match(url.lower().partition("/in/")[2]))

    @staticmethod
    def _same_title(record: dict, title: str | None) -> bool:
        """Same job title, ignoring case and spacing. Blank never matches."""
        stored = " ".join(str(Attio.value(record, "job_title") or "").lower().split())
        wanted = " ".join(str(title or "").lower().split())
        return bool(wanted) and stored == wanted

    @staticmethod
    def _name_key(name: str | None) -> str | None:
        if not name:
            return None
        return " ".join(name.lower().split()) or None


def resolve_row(resolver: Resolver, row) -> tuple[Resolution, Resolution]:
    """Resolve a normalized Row. Company first — a person's company reference
    has to point at something that exists."""
    company = resolver.company(row.company_domain, row.company_name)
    row.company_record = company.record

    if row.is_company_only:
        return company, Resolution()

    person = resolver.person(
        linkedin=row.linkedin,
        email=row.email,
        name=row.name,
        company_domain=row.company_domain,
        name_match=getattr(row, "name_match", False),
        title=row.job_title,
    )
    row.person_record = person.record
    if person.needs_review:
        row.review_reason = person.reason

    # Company tier 2: the matched person's existing employer.
    #
    # "Domain is the unique key" does not survive real data. On a list already
    # ingested, 336 companies looked new purely because the scraper reported a
    # different domain for a company Attio already has — Ashford Hospitality
    # Trust as `ahtreit.com` when the record says `ashfordinc.com`, Realty ONE
    # Group's national domain against a franchise office's. Creating on a domain
    # miss alone would have produced 336 duplicate accounts.
    #
    # When we have confidently matched the person (LinkedIn or email), their
    # existing employer outranks a domain string a scraper found. The mismatched
    # domain is recorded for review, not merged in: a franchise office and its
    # national brand are different accounts, and we cannot tell which case this
    # is from the CSV alone.
    if company.record is None and person.matched and row.company_domain:
        linked = resolver.company_of(person.record)
        if linked is not None:
            row.company_record = linked
            existing = [
                d.get("domain")
                for d in (linked.get("values") or {}).get("domains") or []
            ]
            row.domain_mismatch = (row.company_domain, existing)
            resolver._tick("company_via_person_link")
            company = Resolution(record=linked, matched_by="person_link")

    return company, person
