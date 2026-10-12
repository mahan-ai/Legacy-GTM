"""
The bank cap of the find path (Luka, 2026-10-12): how many of the people
`find` found at one account reach the people CSV, and so the bank (C2).

Why: in October ~560 accounts banked ~3,950 people, and the biggest 37
(21-52 people each) held about 28% of them, mostly leasing agents the L
pull returns by the dozen at a big firm. The loop works about one person
per level per account per cycle, so that bench is never used. Luka: "we can
go after people in larger accounts, but it needs to be limited": no size
gate and no skipped accounts, only limits. Both numbers live in
`config.json`:

  - at most `bank_per_level_cap` (3) people per target level (L1-L4);
  - at most `bank_per_account_cap` (12) people per account.

Who is kept follows the planner's own best-first order
(`tools/planner/fill.py`, `_candidate`'s `rank_key`), so the bank keeps the
people the planner would pick first: the persona's title priority
(`persona.title_priority`, the `personas.json` lists), then a team-page
address printed for the person (an email that costs nothing), then the
persona table order (Head of leasing before Head of operations at L3), then
`found_via` (both sources, then LinkedIn only, then the website only), then
the name and the record id. Deterministic, never random. When the account
cap binds, levels take turns: every level's best person before any level's
second, so a deep level never crowds out a thin one.

Ledger unit: `FoundPerson.ledger_id`, the merge-passed primary record. A
kept person passes; a cut one stops `cap:over_level_cap` or
`cap:over_account_cap` with name, title, persona and level in the detail,
and `cut_rows` lists them for the run report. The kept people stay in
merge's order, so the CSV still reads best-first.
"""
from __future__ import annotations

from .models import FoundPerson
from .persona import PERSONA_NAMES, title_priority

LEVELS = ('L4', 'L3', 'L2', 'L1')
_FOUND_VIA = {'linkedin, website': 0, 'linkedin': 1, 'website': 2}
_UNRANKED = 10_000


def limits(config: dict) -> tuple[int, int]:
    """(per level, per account) from the config. Anything but a whole
    number of at least 1 raises ValueError: a cap of 0 would bank nobody,
    and the account would be stamped as having nobody to find."""
    out = []
    for key in ('bank_per_level_cap', 'bank_per_account_cap'):
        value = config.get(key)
        if value is None:
            # Luka, 2026-10-12: "bank everyone found, searches are just
            # limited" / "i dont want to pay for research and not save it".
            # null = no cap: every person found is banked.
            out.append(None)
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f'config.json: {key} must be null or a whole number >= 1, got {value!r}')
        out.append(value)
    return out[0], out[1]


def rank_key(person: FoundPerson) -> tuple:
    """Best first inside one level of one account (smaller is better)."""
    known = person.persona in PERSONA_NAMES
    return (title_priority(person.persona, person.job_title) if known else _UNRANKED,
            0 if person.email else 1,
            PERSONA_NAMES.index(person.persona) if known else len(PERSONA_NAMES),
            _FOUND_VIA.get(person.found_via, len(_FOUND_VIA)),
            person.full_name.casefold(),
            person.ledger_id)


def _level_index(level: str | None) -> int:
    return LEVELS.index(level) if level in LEVELS else len(LEVELS)


def decide(people: list[FoundPerson], *, per_level: int | None,
           per_account: int | None) -> dict[str, tuple[str, str]]:
    """{ledger_id: (stop code, limit detail)} for every person the cap cuts;
    everyone else is kept. Pure: no ledger, so the history simulation can
    run the exact rule over old CSVs."""
    by_account: dict[str, list[FoundPerson]] = {}
    for person in people:
        by_account.setdefault(person.account.domain, []).append(person)
    cut: dict[str, tuple[str, str]] = {}
    for mine in by_account.values():
        by_level: dict[str, list[FoundPerson]] = {}
        for person in mine:
            by_level.setdefault(person.target_level or '', []).append(person)
        survivors: list[tuple[int, int, tuple, FoundPerson]] = []
        for level, group in by_level.items():
            for turn, person in enumerate(sorted(group, key=rank_key)):
                if per_level is None or turn < per_level:
                    survivors.append((turn, _level_index(level), rank_key(person), person))
                else:
                    cut[person.ledger_id] = ('cap:over_level_cap',
                                             f'{level or "no level"}: {per_level} already kept')
        survivors.sort(key=lambda item: item[:3])
        for _, _, _, person in ([] if per_account is None else survivors[per_account:]):
            cut[person.ledger_id] = ('cap:over_account_cap',
                                     f'{per_account} already kept at the account')
    return cut


def _who(person: FoundPerson) -> str:
    return f'{person.full_name} | {person.job_title} | {person.persona} {person.target_level}'


def cap_people(people: list[FoundPerson], stage, *, per_level: int | None,
               per_account: int | None) -> tuple[list[FoundPerson], list[dict]]:
    """The `cap` station. Every person arrives once and passes or stops in
    input order. Returns (kept people in input order, one row per cut
    person for the run report)."""
    stage.arrive(people)
    cut = decide(people, per_level=per_level, per_account=per_account)
    kept: list[FoundPerson] = []
    rows: list[dict] = []
    for person in people:
        if person.ledger_id not in cut:
            stage.pass_on(person)
            kept.append(person)
            continue
        code, limit = cut[person.ledger_id]
        stage.stop(person, code, detail=f'{_who(person)}; {limit}')
        rows.append({'domain': person.account.domain, 'id': person.ledger_id,
                     'full_name': person.full_name, 'job_title': person.job_title,
                     'persona': person.persona, 'target_level': person.target_level,
                     'found_via': person.found_via, 'linkedin': person.linkedin or '',
                     'reason': code})
    return kept, rows
