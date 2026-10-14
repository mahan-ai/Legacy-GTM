"""
The merge stage of the find path: one person, one CSV row, however many
sources saw them.

The same executive often shows up twice: once in a LinkedIn pull and once
on the firm's own team page (10-05: 31 of the executives the old finder
missed were on team pages, many also on LinkedIn). LinkedIn records are
already unique per profile (`pulls.run_pulls` dedupes across the active
pulls), so the only join left is website to LinkedIn: the normalised name
key, else one other spelling of it (`models.match_name_key`: 10 people on
the 25 test accounts were "Tom" on one source and "Thomas" on the other,
and would have become two people and two sequences). Two LinkedIn
profiles with one name at one account are one person with a duplicate
profile (2026-10-05 proof run: 5 of 253); the best-ranked profile is the
identity and the other stops `merge:duplicate`, flagged.

Last, a person whose LinkedIn URL is a Short-mode URN (or who has none) is
given the public slug URL Attio already holds for them, so banking matches
the existing person instead of flagging them for review.

Ledger unit: every label-passed `SourceRecord.ledger_id`. The record that
becomes the person's identity (the LinkedIn one when there is one) passes;
every other record in the group stops `merge:duplicate` with the primary's
id, so no source row vanishes.
"""
from __future__ import annotations

from .models import FoundPerson, SourceRecord, is_urn_url, match_name_key, name_key
from .persona import PERSONA_NAMES, level_for, role_type_for, title_priority

_LEVEL_RANK = {'L4': 0, 'L3': 1, 'L2': 2, 'L1': 3}
_SOURCES = ('linkedin', 'website')


def _persona_rank(persona: str | None) -> tuple[int, int]:
    """Lower is better: level first (L4 best), then the persona table order."""
    if persona not in PERSONA_NAMES:
        return (len(_LEVEL_RANK), len(PERSONA_NAMES))
    return (_LEVEL_RANK.get(level_for(persona), len(_LEVEL_RANK)), PERSONA_NAMES.index(persona))


def _group_account(records: list[SourceRecord], stage) -> list[list[SourceRecord]]:
    """Groups one account's records into people. Each LinkedIn profile is a
    group; a website record joins the profile with its exact name key (the
    better persona when two profiles share the name), else the one profile
    `models.match_name_key` finds ("Tom" / "Thomas Whyte"), flagged
    `merge:name_variant`; everything else groups by name key."""
    profile_groups: list[list[SourceRecord]] = []
    by_key: dict[str, list[list[SourceRecord]]] = {}
    for record in records:
        if record.source == 'linkedin' and record.linkedin:
            group = [record]
            profile_groups.append(group)
            by_key.setdefault(record.key, []).append(group)

    # Two LinkedIn profiles with one name at one account are one person with a
    # duplicate profile (2026-10-05 proof run: 5 of 253, e.g. "Principal" and
    # "Managing Principal" Russell Galbut). Kept as two, the same human gets a
    # second sequence the next cycle. The best-ranked profile is the identity.
    for key, groups in by_key.items():
        if len(groups) < 2:
            continue
        ranked = sorted(groups, key=lambda g: _persona_rank(g[0].persona))
        for group in ranked[1:]:
            stage.flag(group[0], 'merge:same_name_two_profiles',
                       detail=f'same name as {ranked[0][0].ledger_id}')
            ranked[0].extend(group)
            profile_groups.remove(group)
        by_key[key] = [ranked[0]]

    rest: list[SourceRecord] = []
    for record in records:
        if record.source == 'linkedin' and record.linkedin:
            continue
        if record.source == 'website' and by_key.get(record.key):
            best = min(by_key[record.key], key=lambda g: _persona_rank(g[0].persona))
            best.append(record)
            continue
        rest.append(record)

    name_groups: dict[str, list[SourceRecord]] = {}
    order: list[list[SourceRecord]] = list(profile_groups)
    for record in rest:
        group = _variant_profile(record, profile_groups) if record.source == 'website' else None
        if group is not None:
            stage.flag(group[0], 'merge:name_variant',
                       detail=f'{record.full_name} ({record.ledger_id})')
            group.append(record)
            continue
        # A blank key would join strangers; such a record stands alone.
        key = record.key if record.key.strip() else f'id:{record.ledger_id}'
        if key not in name_groups:
            name_groups[key] = []
            order.append(name_groups[key])
        name_groups[key].append(record)
    return order


def _variant_profile(record: SourceRecord,
                     profile_groups: list[list[SourceRecord]]) -> list[SourceRecord] | None:
    """The one profile a website record is the same person as under another
    spelling, among profiles no website record has joined yet. The
    first-initial tier also needs the same persona: "Jane Smith, Leasing
    Agent" on the page is not "John Smith, Owner" on LinkedIn."""
    open_groups = [g for g in profile_groups if not any(r.source == 'website' for r in g)]
    keys = [g[0].key for g in open_groups]
    found, tier = match_name_key(record.key, keys)
    if found is None or keys.count(found) != 1:
        return None
    group = open_groups[keys.index(found)]
    if tier == 'initial' and group[0].persona != record.persona:
        return None
    return group


def _person_from_group(group: list[SourceRecord], stage) -> FoundPerson:
    linkedin_record = next((r for r in group if r.source == 'linkedin'), None)
    primary = linkedin_record or group[0]
    # Best persona wins; on a tie the firm's own page names the title.
    best = min(group, key=lambda r: (_persona_rank(r.persona), 0 if r.source == 'website' else 1))
    named = linkedin_record or best
    others = [r for r in group if r is not primary]

    stage.pass_on(primary)
    for record in others:
        stage.stop(record, 'merge:duplicate', detail=primary.ledger_id)
    personas = sorted({r.persona for r in group if r.persona}, key=_persona_rank)
    if len(personas) > 1:
        stage.flag(primary, 'merge:persona_conflict', detail=' vs '.join(personas))

    sources = {r.source for r in group}
    job_title = best.job_title or ''
    # a team page that printed the person's own address (one per person:
    # two different addresses for one person is no answer)
    emails = {r.email for r in group if r.email}
    emailed = next((r for r in group if r.email), None) if len(emails) == 1 else None
    return FoundPerson(
        account=primary.account,
        first_name=named.first_name,
        last_name=named.last_name,
        job_title=job_title,
        linkedin=linkedin_record.linkedin if linkedin_record else None,
        persona=best.persona,
        target_level=level_for(best.persona),
        role_type=role_type_for(best.persona, job_title),
        found_via=', '.join(s for s in _SOURCES if s in sources),
        record_ids=[primary.ledger_id] + [r.ledger_id for r in others],
        email=emailed.email if emailed else None,
        email_page=emailed.page_url if emailed else None,
    )


def _bank_links(people: list[FoundPerson], groups: list[list[SourceRecord]],
                bank: list[tuple[str, str, str]], stage) -> None:
    """Gives a person with no public profile URL (a Short-mode URN, or none
    at all) the public slug URL Attio already holds for them, so banking
    (C2) matches the existing person on LinkedIn instead of flagging a
    review or creating a twin. Exact or no-space name keys only, and only
    when exactly one banked person and one found person meet: a wrong
    bridge would overwrite another person's record."""
    slugs: dict[str, str] = {}
    for first, last, url in bank:
        key = name_key(first, last)
        if url and not is_urn_url(url) and key.strip():
            slugs[key] = None if key in slugs and slugs[key] != url else url
    bank_keys = [k for k, v in slugs.items() if v]
    taken = {p.linkedin for p in people if p.linkedin}
    claims: dict[str, list[int]] = {}
    for i, (person, group) in enumerate(zip(people, groups)):
        if person.linkedin and not is_urn_url(person.linkedin):
            continue
        hits = set()
        for key in {r.key for r in group} | {name_key(person.first_name, person.last_name)}:
            found, tier = match_name_key(key, bank_keys)
            if found is not None and tier in ('exact', 'compact'):
                hits.add(found)
        if len(hits) == 1:
            claims.setdefault(hits.pop(), []).append(i)
    for key, owners in claims.items():
        url = slugs[key]
        if len(owners) != 1 or url in taken:
            continue
        person = people[owners[0]]
        stage.flag(person.record_ids[0], 'merge:linkedin_from_bank',
                   detail=f'{person.linkedin or "none"} -> {url}')
        person.linkedin = url


def merge_people(records: list[SourceRecord], stage, *,
                 account_order: list[str] | None = None,
                 bank: dict[str, list[tuple[str, str, str]]] | None = None) -> list[FoundPerson]:
    """Label-passed records in, one FoundPerson per person out. Output order:
    accounts in input order (`account_order`, domains; else first seen),
    then persona table order, then the persona's title priority, then name.
    `bank` is {domain: [(first, last, linkedin url)]} of the people Attio
    already holds at each account (read by `accounts.load_bank`)."""
    stage.arrive(records)
    by_account: dict[str, list[SourceRecord]] = {}
    for record in records:
        by_account.setdefault(record.account.domain, []).append(record)
    domains = [d for d in (account_order or []) if d in by_account]
    domains += [d for d in by_account if d not in domains]

    people: list[FoundPerson] = []
    for domain in domains:
        groups = _group_account(by_account[domain], stage)
        found = [_person_from_group(g, stage) for g in groups]
        _bank_links(found, groups, (bank or {}).get(domain, []), stage)
        found.sort(key=lambda p: (_persona_rank(p.persona)[1],
                                  title_priority(p.persona, p.job_title),
                                  p.full_name.casefold()))
        people.extend(found)
    return people
