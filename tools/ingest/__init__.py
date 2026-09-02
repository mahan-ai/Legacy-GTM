"""
Lead ingest pipeline for the Nairon GTM CRM (Attio).

Six stations, specified in `tools/ingest/docs/ingest-flow.md`:

    1 MAP + CLEAN   source CSV -> canonical fields, 13 checks   normalize.py, sources.py
    2 MATCH         resolve person/company, never blind-create  resolve.py
    3 ENRICH        niche, sub-niche, seniority, role_type      enrich.py
    4 SCREEN        eligibility; suppressed rows still written  screen.py
    5 WRITE         company first, merge-safe                   write.py
    6 QUEUE         campaign queue for review before send       queue.py

Everything is dry-run by default. `--apply` is the only thing that mutates the
CRM, and it is never the default in any entry point.
"""

__all__ = ["attio", "normalize", "sources", "resolve"]
