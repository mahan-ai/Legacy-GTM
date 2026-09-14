"""
The hand-off to `tools/ingest`: a CSV in the shape `tools/ingest/sources.py`
can map (a WP4 `Mapping` reads this column order), and a save-as-you-go
sink for paid finder results so a killed run never loses a hit it already
paid for.
"""
from __future__ import annotations

import csv
import json
import os
from dataclasses import asdict

from .models import Find, Person

CSV_COLUMNS = (
    'first_name', 'last_name', 'job_title', 'email', 'email_verification',
    'linkedin', 'company_domain', 'company_name', 'slice', 'bench',
    'target_level', 'role_type', 'source_list',
)


def write_csv(people: list[Person], path: str, *, source_list: str) -> str:
    """Everyone the run produced goes in — with an email or without
    (process rule 4) — so this takes the union of roster-derived people
    that reached and passed `rank`, never only the emailable ones.
    `company_domain` is always the account's own domain, never the host of
    an off-domain finder email, so ingest resolves to the right company.
    """
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for person in people:
            writer.writerow({
                'first_name': person.first_name,
                'last_name': person.last_name,
                'job_title': person.job_title or '',
                'email': person.email or '',
                'email_verification': person.email_verification or '',
                'linkedin': person.linkedin or '',
                'company_domain': person.account.domain,
                'company_name': person.account.name,
                'slice': person.slice or '',
                'bench': 'true' if person.bench else 'false',
                'target_level': person.target_level or '',
                'role_type': person.role_type or '',
                'source_list': source_list,
            })
    return path


class FindSink:
    """Save-as-you-go for the finder waterfall: one JSON object per line,
    flushed and `fsync`'d on every append, so a paid hit already survives on
    disk before the next vendor call can fail or the run can be killed —
    the exact failure mode `e2e-tests.md` names ("Hunter's run lost before
    it wrote")."""

    def __init__(self, path: str) -> None:
        directory = os.path.dirname(os.path.abspath(path))
        if directory:
            os.makedirs(directory, exist_ok=True)
        self._path = path
        self._fh = open(path, 'a')

    def append(self, find: Find) -> None:
        self._fh.write(json.dumps(asdict(find)) + '\n')
        self._fh.flush()
        os.fsync(self._fh.fileno())

    def close(self) -> None:
        self._fh.close()
