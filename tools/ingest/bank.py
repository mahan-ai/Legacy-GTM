"""
The people bank's account stamp (C2, 2026-10-05).

People are found once per account: the persona search pulls everyone worth
knowing at a company into Attio, and later cycles pick from that bank and
pay only for an email lookup. `companies.people_found_at` is how the planner
knows which accounts were already searched, so it asks for a find run only
for accounts that never were. That is why every account in the finder's
accounts file is stamped, including the ones where nobody was found: an
empty search is still a search.

The one exception is an account where a person failed to write. Stamping it
would mark it done while someone found there never reached the bank, so it
is stopped instead and gets searched again.

One implementation, two callers: `run.py` (the CLI) and `pipeline.py`
(the Lambda never passes an accounts file).

The same PUT carries the finder's identity corrections (C10, 2026-10-05):
the company `name` when the identity station says the Attio name is a
building or a parent brand and the firm's own site name verifies, and the
company `linkedin` when the finder found the right page. The finder never
writes Attio; this is the one place its corrections land. `write_identity`
is the identity-only run that backfills them for accounts searched before
the identity station existed, with no stamp. A correction is written only
while Attio still holds what the finder read: a name or page someone
changed after the file was made is never overwritten by a stale file.

The identity-only run is also the apply path of the ICP pre-check
(2026-10-08): the identity CSV's `icp_verdict` becomes `icp_status` on an
account whose icp_status is blank, never over one already set.
"""
from __future__ import annotations

from dataclasses import dataclass

from .attio import Attio
from .normalize import clean_domain, clean_linkedin
from .sources import read_csv

COMPANIES = "companies"
UNREACHABLE = "Unreachable"   # companies.icp_status: binned, never picked again
ACCOUNTS_COLUMNS = ("record_id", "company_domain", "people_found")
# C9 (2026-10-05): the finder's identity station adds these after the first
# three. All optional, so an accounts file from before it still reads and its
# accounts are stamped exactly as before.
IDENTITY_COLUMNS = ("attio_name", "site_name", "name_action",
                    "attio_linkedin", "linkedin", "linkedin_action",
                    # The identity command's ICP pre-check (2026-10-08): Attio's
                    # icp_status as the finder read it and the model's verdict.
                    # Only the identity CSV carries them; optional everywhere.
                    "attio_icp_status", "icp_verdict")
# The ICP pre-check's verdicts (tools/finder/icp.py) as companies.icp_status
# options. 'unclear' is not here: it writes nothing (fail closed).
ICP_OPTIONS = {
    "in_icp": "In ICP",
    "out_commercial": "Out - Commercial",
    "out_hoa": "Out - HOA",
    "out_str": "Out - STR",
    "out_not_pm": "Out - Not PM",
}
# What the identity-only run needs to decide a write. A file without them is
# the wrong file (an old accounts.csv), not a file with nothing to write.
IDENTITY_REQUIRED = ("record_id", "company_domain", "site_name", "name_action",
                     "linkedin", "linkedin_action")
# Columns only the identity CSV carries. An accounts file with them is the
# identity CSV passed to the stamp by mistake: `tools.finder identity`
# searched nobody, so stamping its accounts would tell the planner they
# were searched and it would never send them to the finder.
IDENTITY_ONLY_COLUMNS = ("name_source", "linkedin_source", "detail")


class AccountsFileError(ValueError):
    """The file can't be read as the finder's accounts.csv (C1) or identity
    CSV (C9)."""


@dataclass
class AccountRow:
    index: int
    record_id: str | None
    company_domain: str | None
    people_found: int | None
    # The identity corrections (C10); None on a file without the columns.
    attio_name: str | None = None
    site_name: str | None = None
    name_action: str | None = None       # 'write' | 'keep' | 'unverified' | 'retry'
    attio_linkedin: str | None = None
    linkedin: str | None = None
    linkedin_action: str | None = None   # 'write' | 'keep' | 'none'
    attio_icp_status: str | None = None  # companies.icp_status as the finder read it
    icp_verdict: str | None = None       # the ICP pre-check's verdict (ICP_OPTIONS, 'unclear')

    @property
    def ledger_id(self) -> str:
        # File position, like ingest's `row:<i>`; the record id rides in
        # each stop's detail.
        return f"acct:{self.index}"


def _int_or_none(raw: str | None) -> int | None:
    try:
        return int((raw or "").strip())
    except ValueError:
        return None


def _read_rows(path: str, required: tuple[str, ...], expected: str,
               refused: tuple[str, ...] = ()) -> list[AccountRow]:
    rows, headers = read_csv(path)
    present = {(h or "").strip() for h in headers}
    missing = [c for c in required if c not in present]
    if missing:
        raise AccountsFileError(
            f"{path}: {expected} is missing column(s) {', '.join(missing)}")
    wrong = [c for c in refused if c in present]
    if wrong:
        raise AccountsFileError(
            f"{path}: this is the finder's identity CSV (it has {', '.join(wrong)}), "
            f"not its accounts file: stamping it would mark accounts the identity "
            f"command never searched. Pass the -accounts.csv, or run `identity` on it")
    out = []
    for i, raw in enumerate(rows):
        # A None key holds the cells past the last header: not ours to read.
        cells = {k.strip(): (v or "").strip() for k, v in raw.items() if k is not None}
        out.append(AccountRow(
            index=i,
            record_id=cells.get("record_id") or None,
            company_domain=clean_domain(cells.get("company_domain")),
            people_found=_int_or_none(cells.get("people_found")),
            **{c: cells.get(c) or None for c in IDENTITY_COLUMNS},
        ))
    return out


def read_accounts_file(path: str) -> list[AccountRow]:
    """Read the finder's accounts.csv. Raises AccountsFileError when a
    column the stamp needs is missing, or when the file is the identity CSV
    (IDENTITY_ONLY_COLUMNS); blank cells read as None, and so do the
    identity columns of a file that has none."""
    return _read_rows(path, ("record_id", "company_domain"),
                      f"accounts file (expected {','.join(ACCOUNTS_COLUMNS)})",
                      refused=IDENTITY_ONLY_COLUMNS)


def read_identity_file(path: str) -> list[AccountRow]:
    """Read the finder's identity CSV (C9) for the identity-only run. Also
    reads a new-format accounts.csv, which carries the same columns."""
    return _read_rows(path, IDENTITY_REQUIRED, "identity file")


def _name_as_read(record: dict, domain: str | None) -> str | None:
    """Attio's company name as the finder's identity station reads it into
    `attio_name` (C8): trimmed, None when blank or only the domain."""
    name = (Attio.value(record, "name") or "").strip()
    return name if name and name.casefold() != (domain or "") else None


def _page(url: str | None) -> str | None:
    """A LinkedIn page compared as a URL; text that isn't one, as itself."""
    return clean_linkedin(url) or (url or "").strip() or None


def identity_values(acct: AccountRow, record: dict) -> tuple[dict, dict, dict]:
    """The company corrections an accounts or identity row asks for (C10):
    `name = site_name` when name_action is 'write', `linkedin` when
    linkedin_action is 'write', `icp_status = Unreachable` when it is
    'unverified', and `icp_status` from the ICP pre-check's verdict on a
    blank account (ICP_OPTIONS; 2026-10-08). Any other action ('keep',
    'retry', 'none', an 'unclear' verdict) writes nothing, and so does
    a value Attio already holds (LinkedIn compared as a URL: case, scheme,
    www. and a trailing slash don't count). A correction is stale when Attio
    no longer holds what the finder read (the row's attio_name /
    attio_linkedin): someone changed it after the file was made, and the
    file must not overwrite them. Returns the values for the PUT,
    {field: 'old -> new'} for each one in it, and {field: why} for each
    stale one held back."""
    values: dict = {}
    fixed: dict = {}
    stale: dict = {}
    if acct.name_action == "write" and acct.site_name:
        old = Attio.value(record, "name")
        if acct.site_name != old:
            if _name_as_read(record, acct.company_domain) == acct.attio_name:
                values["name"] = acct.site_name
                fixed["name"] = f"{old or '-'} -> {acct.site_name}"
            else:
                stale["name"] = (f"'{acct.site_name}' not written: Attio now holds "
                                 f"'{old or ''}', the file read '{acct.attio_name or ''}'")
    # Written in the canonical https://www. form the CRM already stores.
    new_li = clean_linkedin(acct.linkedin) if acct.linkedin_action == "write" else None
    if new_li:
        old = Attio.value(record, "linkedin")
        if new_li != clean_linkedin(old):
            if _page(old) == _page(acct.attio_linkedin):
                values["linkedin"] = new_li
                fixed["linkedin"] = f"{old or '-'} -> {new_li}"
            else:
                stale["linkedin"] = (f"{new_li} not written: Attio now holds "
                                     f"{old or 'none'}, the file read "
                                     f"{acct.attio_linkedin or 'none'}")
    # Luka, 2026-10-05: "if couldn't be confirmed automatically just bin
    # them. mark them as uncontactable so we dont run the account again."
    # icp_status Unreachable: the planner never picks it again. Held back,
    # like a name, when Attio's name changed after the finder read it.
    if acct.name_action == "unverified":
        old = Attio.value(record, "icp_status")
        # An Out verdict already keeps the account out of every batch and says
        # why; binning over it lost that (2026-10-08: rh-45.com, Out - Not PM
        # as a London firm, binned to Unreachable, later un-binned to In ICP).
        if old != UNREACHABLE and not (old or "").startswith("Out"):
            if _name_as_read(record, acct.company_domain) == acct.attio_name:
                values["icp_status"] = UNREACHABLE
                fixed["binned"] = f"icp_status {old or '-'} -> {UNREACHABLE}"
            else:
                stale["binned"] = (f"not binned: Attio now holds '{Attio.value(record, 'name') or ''}', "
                                   f"the file read '{acct.attio_name or ''}'")
    # The ICP pre-check (2026-10-08): its verdict becomes icp_status only on
    # an account whose icp_status is blank, never over a TAM or research
    # verdict, and only for a confirmed account (keep / write; an
    # unverified one is binned above). 'unclear' writes nothing. A status
    # set after the finder read a blank one is someone else's verdict:
    # held back, flagged stale.
    option = ICP_OPTIONS.get((acct.icp_verdict or "").strip())
    if option and acct.name_action in ("keep", "write"):
        old = Attio.value(record, "icp_status")
        if not old:
            values["icp_status"] = option
            fixed["icp"] = f"icp_status - -> {option} ({acct.icp_verdict})"
        elif old != option and not acct.attio_icp_status:
            stale["icp"] = (f"{option} not written: Attio now holds '{old}', "
                            f"the file read it blank")
    return values, fixed, stale


def _fixed_flag(field: str) -> str:
    """`name_fixed` / `linkedin_fixed`; a binned account is just `binned`;
    an ICP verdict written is `icp_set`."""
    if field == "binned":
        return field
    return "icp_set" if field == "icp" else f"{field}_fixed"


def _read_companies(attio, rows: list[AccountRow]) -> tuple[dict, str | None]:
    """The rows' companies by id, one batched read (read-only, so it runs in a
    dry run too). A failed read returns its error for every row to stop on."""
    ids = list(dict.fromkeys(a.record_id for a in rows if a.record_id))
    if not ids:
        return {}, None
    try:
        return attio.by_ids(COMPANIES, ids), None
    except Exception as e:
        return {}, str(e)[:160]


def stamp_people_found(attio, accounts: list[AccountRow], ledger, *, today: str,
                       failed_domains: set[str] | frozenset = frozenset()) -> dict:
    """Stage `stamp`: write `people_found_at = today` and `people_found` (the
    file's count, 0 included: the planner skips a 0) on every account in the
    file, plus the identity corrections the row asks for (`identity_values`),
    flagged `stamp:name_fixed` / `stamp:linkedin_fixed` with `old -> new`,
    or `stamp:name_stale` / `stamp:linkedin_stale` when Attio changed after
    the finder read it (the stamp is still written, the correction is not).
    One read of the companies by id (read-only, so it runs in a dry run
    too), then one PUT-by-id per account, a no-op in a dry run."""
    stage = ledger.stage("stamp", input="accounts")
    stage.arrive(accounts)
    by_reason: dict[str, int] = {}
    passed = 0
    fixed_count = {"name": 0, "linkedin": 0, "binned": 0, "icp": 0}
    stale_count = 0

    def stop(acct: AccountRow, code: str, detail: str) -> None:
        stage.stop(acct, code, detail=detail)
        by_reason[code] = by_reason.get(code, 0) + 1

    found, read_error = _read_companies(attio, accounts)

    seen: dict[str, int] = {}
    for acct in accounts:
        if read_error is not None:
            stop(acct, "stamp:failed", read_error)
            continue
        if not acct.record_id:
            stop(acct, "stamp:no_record_id", acct.company_domain or "")
            continue
        if acct.record_id in seen:
            stop(acct, "stamp:duplicate", f"row {seen[acct.record_id]}")
            continue
        seen[acct.record_id] = acct.index
        if acct.record_id not in found:
            stop(acct, "stamp:no_company", acct.record_id)
            continue
        if acct.company_domain and acct.company_domain in failed_domains:
            stop(acct, "stamp:people_write_failed", f"{acct.record_id} {acct.company_domain}")
            continue
        values = {"people_found_at": today}
        if acct.people_found is not None:
            values["people_found"] = acct.people_found
        corrections, fixed, stale = identity_values(acct, found[acct.record_id])
        values.update(corrections)
        try:
            attio.merge(COMPANIES, acct.record_id, values)
        except Exception as e:
            stop(acct, "stamp:failed", f"{acct.record_id}: {e}"[:160])
            continue
        for field, detail in fixed.items():
            stage.flag(acct, f"stamp:{_fixed_flag(field)}", detail=f"{acct.record_id} {detail}")
            fixed_count[field] += 1
        for field, detail in stale.items():
            stage.flag(acct, f"stamp:{field}_stale", detail=f"{acct.record_id} {detail}")
            stale_count += 1
        stage.pass_on(acct)
        passed += 1

    done_key = "would_stamp" if attio.dry_run else "stamped"
    return {"accounts": len(accounts), done_key: passed, "date": today,
            "names_fixed": fixed_count["name"],
            "linkedins_fixed": fixed_count["linkedin"],
            "binned": fixed_count["binned"],
            "icp_set": fixed_count["icp"],
            "stale": stale_count,
            "by_reason": by_reason}


def write_identity(attio, rows: list[AccountRow], ledger) -> dict:
    """Stage `identity` (C10): the identity-only run. The same name / linkedin
    corrections the stamp writes, for accounts searched before the identity
    station existed; never `people_found_at`, never `people_found`. One read
    of the companies by id (read-only, so it runs in a dry run too), then one
    PUT-by-id per row with something to write, a no-op in a dry run. The
    same record id on a later row stops `identity:duplicate` (first row
    wins, the stamp's rule). A row whose every correction is stale
    (`identity_values`) stops `identity:stale`; one whose actions ask for
    nothing (keep, unverified, none), or whose values Attio already holds,
    stops `identity:nothing_to_write`. A row written with one stale
    correction left out is flagged `identity:<field>_stale`."""
    stage = ledger.stage("identity", input="identity")
    stage.arrive(rows)
    by_reason: dict[str, int] = {}
    passed = 0
    fixed_count = {"name": 0, "linkedin": 0, "binned": 0, "icp": 0}
    stale_count = 0

    def stop(acct: AccountRow, code: str, detail: str) -> None:
        stage.stop(acct, code, detail=detail)
        by_reason[code] = by_reason.get(code, 0) + 1

    found, read_error = _read_companies(attio, rows)

    seen: dict[str, int] = {}
    for acct in rows:
        if read_error is not None:
            stop(acct, "identity:failed", read_error)
            continue
        if not acct.record_id:
            stop(acct, "identity:no_record_id", acct.company_domain or "")
            continue
        if acct.record_id in seen:
            stop(acct, "identity:duplicate", f"{acct.record_id} row {seen[acct.record_id]}")
            continue
        seen[acct.record_id] = acct.index
        if acct.record_id not in found:
            stop(acct, "identity:no_company", acct.record_id)
            continue
        values, fixed, stale = identity_values(acct, found[acct.record_id])
        if not values:
            if stale:
                stop(acct, "identity:stale", f"{acct.record_id} " + "; ".join(stale.values()))
                stale_count += len(stale)
            else:
                stop(acct, "identity:nothing_to_write",
                     f"{acct.record_id} name {acct.name_action or '-'}, "
                     f"linkedin {acct.linkedin_action or '-'}")
            continue
        try:
            attio.merge(COMPANIES, acct.record_id, values)
        except Exception as e:
            stop(acct, "identity:failed", f"{acct.record_id}: {e}"[:160])
            continue
        for field, detail in fixed.items():
            stage.flag(acct, f"identity:{_fixed_flag(field)}", detail=f"{acct.record_id} {detail}")
            fixed_count[field] += 1
        for field, detail in stale.items():
            stage.flag(acct, f"identity:{field}_stale", detail=f"{acct.record_id} {detail}")
            stale_count += 1
        stage.pass_on(acct)
        passed += 1

    done_key = "would_write" if attio.dry_run else "written"
    return {"accounts": len(rows), done_key: passed,
            "names_fixed": fixed_count["name"],
            "linkedins_fixed": fixed_count["linkedin"],
            "binned": fixed_count["binned"],
            "icp_set": fixed_count["icp"],
            "stale": stale_count,
            "by_reason": by_reason}
