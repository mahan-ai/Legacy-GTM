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
"""
from __future__ import annotations

from dataclasses import dataclass

from .normalize import clean_domain
from .sources import read_csv

COMPANIES = "companies"
ACCOUNTS_COLUMNS = ("record_id", "company_domain", "people_found")


class AccountsFileError(ValueError):
    """The accounts file can't be read as the finder's C1 accounts.csv."""


@dataclass
class AccountRow:
    index: int
    record_id: str | None
    company_domain: str | None
    people_found: int | None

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


def read_accounts_file(path: str) -> list[AccountRow]:
    """Read the finder's accounts.csv. Raises AccountsFileError when a
    column the stamp needs is missing; blank cells read as None."""
    rows, headers = read_csv(path)
    present = {(h or "").strip() for h in headers}
    missing = [c for c in ("record_id", "company_domain") if c not in present]
    if missing:
        raise AccountsFileError(
            f"{path}: accounts file is missing column(s) {', '.join(missing)}; "
            f"expected {','.join(ACCOUNTS_COLUMNS)}")
    out = []
    for i, raw in enumerate(rows):
        cells = {(k or "").strip(): (v or "").strip() for k, v in raw.items()}
        out.append(AccountRow(
            index=i,
            record_id=cells.get("record_id") or None,
            company_domain=clean_domain(cells.get("company_domain")),
            people_found=_int_or_none(cells.get("people_found")),
        ))
    return out


def stamp_people_found(attio, accounts: list[AccountRow], ledger, *, today: str,
                       failed_domains: set[str] | frozenset = frozenset()) -> dict:
    """Stage `stamp`: write `people_found_at = today` and `people_found` (the
    file's count, 0 included: the planner skips a 0) on every account in the
    file. One read of the companies by id (read-only, so it runs in a dry run
    too), then one PUT-by-id per account, a no-op in a dry run."""
    stage = ledger.stage("stamp", input="accounts")
    stage.arrive(accounts)
    by_reason: dict[str, int] = {}
    passed = 0

    def stop(acct: AccountRow, code: str, detail: str) -> None:
        stage.stop(acct, code, detail=detail)
        by_reason[code] = by_reason.get(code, 0) + 1

    ids = list(dict.fromkeys(a.record_id for a in accounts if a.record_id))
    read_error = None
    found: dict = {}
    if ids:
        try:
            found = attio.by_ids(COMPANIES, ids)
        except Exception as e:
            read_error = str(e)[:160]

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
        try:
            values = {"people_found_at": today}
            if acct.people_found is not None:
                values["people_found"] = acct.people_found
            attio.merge(COMPANIES, acct.record_id, values)
        except Exception as e:
            stop(acct, "stamp:failed", f"{acct.record_id}: {e}"[:160])
            continue
        stage.pass_on(acct)
        passed += 1

    done_key = "would_stamp" if attio.dry_run else "stamped"
    return {"accounts": len(accounts), done_key: passed, "date": today,
            "by_reason": by_reason}
