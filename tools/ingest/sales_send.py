"""
The per-lead sales email (hook x magnet, phase 1; Luka 2026-10-25/26).

Email 1 is written per person (hook line plus the magnet line from the
Outreach Copy sheet), verified, rendered into Attio for Luka, approved there,
and sent word for word into one of the 4 per-level Smartlead campaigns as 4
lead variables ({{subject_1}}, {{email_1}}, {{email_2}}, {{email_3}}). This
module holds the pieces every step of that path shares, so the render, the
approval, dispatch, the read-back and the operator CLI can never disagree:

- the names (`PER_LEAD_VARS`, the hidden send_vars keys, `MAGNET_TOKEN`,
  `RETIRED_SALES_CAMPAIGNS`, `E2E_ADDRESS_RE`);
- the review_email format and its parser (`format_review_email`,
  `parse_review_email`). Code does nothing to Luka's approved text beyond
  splitting the Subject line from the body (2026-10-25: "No code checks on
  Luka's own Attio edits");
- the send_vars fill (`build_send_vars`) and the 4 lead variables
  (`per_lead_vars`);
- dispatch's gate (`per_lead_hold`): approved emails never expire;
- the per-push read-back (`readback_lead`, ruled 2026-10-26: "Read-back runs
  right after each push, comparing Smartlead to the approved Attio text");
- the archive refusal and the review-report check every refuser shares
  (`archive_refusal`, `review_report`).

Imports only `.attio` at module level (the contract allows `.attio` and
`.reply_text`; it ships in the Lambda zip; no cycle with dispatch, review
and preflight, which import it).
`smartlead` and `report` are imported lazily inside the functions that need
them.

    python3 -m tools.ingest.sales_send gate <plan_date> <batch>...   # dispatch.sh's refusals
"""
from __future__ import annotations

import json
import os
import re
import sys
import time

from .attio import Attio

# ------------------------------------------------------------------ names

MAGNET_TOKEN = "magnet"
PER_LEAD_VARS = ("subject_1", "email_1", "email_2", "email_3")
# The hidden send_vars keys. `_campaign` is a copy of dispatch.SV_CAMPAIGN
# (pinned equal in test_sales_send), never imported: dispatch imports us.
SV_CAMPAIGN = "_campaign"
SV_HOOK, SV_MAGNET, SV_CONFIG, SV_BATCH = "_hook_id", "_magnet_id", "_config_version", "_batch"
SEND_VARS_KEYS = (SV_BATCH, SV_CAMPAIGN, SV_CONFIG, SV_HOOK, SV_MAGNET) + PER_LEAD_VARS
# The person fields and the approval switch (copies of dispatch's, pinned).
SEND_VARS, REVIEW_EMAIL, HOOK_STATUS = "send_vars", "review_email", "hook_status"
DRAFT, APPROVED, REJECTED, NONE = "draft", "approved", "rejected", "none"
# The enrollment's create-only text fields (schema.py, W5's DS-2).
ENROLLMENT_FIELDS = ("hook_id", "magnet_id", "config_version")
NEVER_SENT = "Never sent"          # account_state.NEVER_SENT_OUTCOME, pinned
PAUSED = "Paused"

PROD_MAGNET_CAMPAIGNS = (
    "sales/Leasing/L4/C-suite/11-250/magnet",
    "sales/Leasing/L3/Head/11-250/magnet",
    "sales/Leasing/L2/Manager/11-250/magnet",
    "sales/Leasing/L1/Agent/11-250/magnet",
)
DEV_PREFIX = "dev-e2e/"
# The 5 legacy email sales campaigns (paused 2026-10-25/26). Any Email push
# into one is held push:campaign_retired, approved or not (F15.12). Read-only:
# the fence edits no campaign.
RETIRED_SALES_CAMPAIGNS = frozenset({"4086413", "4091651", "4091654", "4091659", "4086417"})

E2E_ADDRESS_RE = re.compile(
    r"^[a-z.]+\+e2e-[a-z0-9-]{1,48}@(naironapp|naironteam|naironworks|getnairon)\.com$")

READBACK_RETRY_S = 5

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# The one archive file (F24). Absent in the Lambda zip: nothing is archived
# there, and the Lambda never dispatches a batch.
ARCHIVE_PATH = os.path.join(_REPO_ROOT, "context", "process", "workflows", "batch",
                            "archived-batches.json")
REVIEW_REFUSAL = ("REFUSED: {batch} has per-lead drafts but no matching review report: "
                  "re-run review render --apply")


def is_e2e(email) -> bool:
    """One of our own test inboxes (`+e2e-` tag on our domains)."""
    return bool(E2E_ADDRESS_RE.match(str(email or "").strip().lower()))


def is_magnet_campaign(name) -> bool:
    """The raw last `/` token of the campaign name, lowercased, is `magnet`.
    Never built on dispatch.use_case_token (which returns None for it)."""
    return str(name or "").split("/")[-1].strip().lower() == MAGNET_TOKEN


def uses_per_lead_copy(copy_vars) -> bool:
    """The campaign's copy carries the per-lead variables: its email 1 is
    the approved review_email, never a template."""
    return any(v in PER_LEAD_VARS for v in (copy_vars or ()))


def pause_allowed(campaign_name) -> bool:
    """The read-back pause fence: only the 4 magnet campaigns and dev-e2e/."""
    name = str(campaign_name or "")
    return name in PROD_MAGNET_CAMPAIGNS or name.startswith(DEV_PREFIX)


def routing_has_per_lead(routing) -> bool:
    """A routing file whose rows require the per-lead variables (the
    planner copies a row's Required vars into `require`), known offline,
    before Attio or Smartlead is read."""
    if not isinstance(routing, dict):
        return False
    for entry in routing.values():
        if not isinstance(entry, dict) or "campaigns" not in entry:
            continue
        needed = set(entry.get("require") or [])
        for names in (entry.get("require_by_campaign") or {}).values():
            needed |= set(names or [])
        if needed & set(PER_LEAD_VARS):
            return True
    return False


# ------------------------------------------------- review_email format

_HEADER = re.compile(r"^(campaign|pair|verifier|variant [a-z])\s*:", re.I)
_SUBJECT = re.compile(r"^subject\s*:\s*(.*)$", re.I)
_NEWLINES = re.compile(r"[ \t]*(?:\r\n|\r|\n|\u2028|\u2029)+[ \t]*")


def _flat(text) -> str:
    return _NEWLINES.sub(" ", str(text or "")).strip()


def format_review_email(campaign, pair_label, verifier_note, subject, body) -> str:
    """The text Luka reads and edits in the "To approve" view. Any newline
    in the three header values is flattened to a space, so a header can
    never spill into the Subject line."""
    return (f"Campaign: {_flat(campaign)}\nPair: {_flat(pair_label)}\n"
            f"Verifier: {_flat(verifier_note)}\n\nSubject: {subject}\n\n{body}")


def parse_review_email(text):
    """(subject, body), or None when there is no Subject line, the subject
    is empty or the body is empty. CRLF becomes LF and lines are
    right-stripped; leading header lines (Campaign, Pair, Verifier,
    Variant X) and blank lines are skipped; the words are never changed."""
    if text is None:
        return None
    lines = [line.rstrip() for line in
             str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    i = 0
    while i < len(lines) and (not lines[i].strip() or _HEADER.match(lines[i].lstrip())):
        i += 1
    if i >= len(lines):
        return None
    m = _SUBJECT.match(lines[i].lstrip())
    if not m or not m.group(1).strip():
        return None
    body = "\n".join(lines[i + 1:]).strip()
    if not body:
        return None
    return m.group(1).strip(), body


# ------------------------------------------------------------- the fill

_TOKEN = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")
_FIRST = {"first_name": "first_name", "firstName": "first_name", "firstname": "first_name"}
_ALL = {**_FIRST, "company": "company", "listing_name": "listing_name"}


def _fill(text, values: dict, names: dict) -> tuple[str, list[str]]:
    """`text` with each `{{name}}` in `names` replaced by its non-blank
    value; every token left (unknown, or blank value) is listed."""
    unfilled: list[str] = []

    def sub(m: re.Match) -> str:
        key = names.get(m.group(1))
        value = str(values.get(key) or "").strip() if key else ""
        if value:
            return value
        if m.group(1) not in unfilled:
            unfilled.append(m.group(1))
        return m.group(0)

    out = _TOKEN.sub(sub, str(text or ""))
    if ("{{" in _TOKEN.sub("", out) or "}}" in _TOKEN.sub("", out)) and "{{" not in unfilled:
        unfilled.append("{{")
    return out, unfilled


def build_send_vars(*, campaign_name, hook_id, magnet_id, config_version, batch,
                    subject_1, email_1, email_2_template, email_3_template,
                    values) -> tuple[dict, list[str]]:
    """(send_vars, unfilled). `subject_1` and `email_1` get only
    {{first_name}} (prepare already filled {{company}} and {{listing_name}},
    F13.11); emails 2-3 get {{first_name}}, {{company}} (the short name) and
    {{listing_name}}, from `values` only. `company_name` (the full name) is
    never a fill source: a template naming it stays unfilled. Anything left
    is listed (the render stops it review:missing_variable). No
    `_expires_at`: approved emails never expire."""
    values = dict(values or {})
    s1, u1 = _fill(subject_1, values, _FIRST)
    e1, u2 = _fill(email_1, values, _FIRST)
    e2, u3 = _fill(email_2_template, values, _ALL)
    e3, u4 = _fill(email_3_template, values, _ALL)
    unfilled = list(dict.fromkeys(u1 + u2 + u3 + u4))
    sv = {SV_CAMPAIGN: str(campaign_name or ""), SV_HOOK: str(hook_id or ""),
          SV_MAGNET: str(magnet_id or ""), SV_CONFIG: str(config_version or ""),
          SV_BATCH: str(batch or ""),
          "subject_1": s1, "email_1": e1, "email_2": e2, "email_3": e3}
    return sv, unfilled


def per_lead_vars(review_email, send_vars) -> dict:
    """The 4 lead variables, exactly: subject and body from the approved
    review_email, emails 2-3 from send_vars. Plain text (HTML is added at
    the Smartlead boundary only). Raises ValueError when the review_email
    does not parse (per_lead_hold holds that person first)."""
    parsed = parse_review_email(review_email)
    if parsed is None:
        raise ValueError("review_email has no Subject line, an empty subject or an empty body")
    sv = send_vars or {}
    return {"subject_1": parsed[0], "email_1": parsed[1],
            "email_2": str(sv.get("email_2") or ""), "email_3": str(sv.get("email_3") or "")}


def followup_problems(text) -> list[str]:
    """What is wrong with an email 2 or 3 as code filled it: empty, a brace
    left, an em or en dash."""
    t = str(text or "")
    problems = []
    if not t.strip():
        problems.append("empty")
    if "{{" in t or "}}" in t:
        problems.append("leftover braces")
    if "\u2014" in t or "\u2013" in t:
        problems.append("dash")
    return problems


def enrollment_values(send_vars) -> dict:
    """The ids written on the Attio enrollment row (create-only fields)."""
    sv = send_vars or {}
    return {"hook_id": str(sv.get(SV_HOOK) or ""), "magnet_id": str(sv.get(SV_MAGNET) or ""),
            "config_version": str(sv.get(SV_CONFIG) or "")}


def enrollment_magnet(row) -> str:
    """The magnet id an enrollment row offered, '' when none."""
    return str(Attio.value(row or {}, "magnet_id") or "").strip()


# ---------------------------------------------------------------- the gate

def per_lead_hold(person, send_vars, campaign_name, *, sent_magnets=frozenset(),
                  batch, rendered_ids):
    """None when this approved per-lead email may go; else (push code, why).
    First true wins:

      1. no send_vars written for this campaign       push:review_pending
      2. hook_status rejected                         push:review_rejected
      3. stale: send_vars `_batch` is not `batch`, or the person is not in
         this batch's newest review report           push:per_lead_stale
      4. not approved                                 push:review_pending
      5. a blank `_hook_id`, `_magnet_id`, `_config_version`
                                                      push:per_lead_invalid
      6. the review_email does not parse (no Subject line, empty subject,
         empty body)                                  push:per_lead_invalid
      7. email 2 or 3 empty, with a brace left or a dash
                                                      push:per_lead_invalid
      8. `_magnet_id` already sent to this person      push:magnet_already_sent

    Stale comes before "not approved" so an old round's draft, never
    approved, is named stale (F23.5) and the Cursor gate can list it. It
    never reads `_expires_at` and never compares against a render, and it
    makes no content check on Luka's body (A5): the only refusal on his
    text is the structural Subject split."""
    sv = send_vars or {}
    if not sv or sv.get(SV_CAMPAIGN) != campaign_name:
        return "push:review_pending", f"no send_vars written for {campaign_name}"
    status = Attio.value(person or {}, HOOK_STATUS)
    if status == REJECTED:
        return "push:review_rejected", "hook_status is 'rejected'"
    rid = (person or {}).get("id", {}).get("record_id")
    if str(sv.get(SV_BATCH) or "") != str(batch or "") or not batch:
        return "push:per_lead_stale", (f"send_vars _batch is {sv.get(SV_BATCH)!r}, "
                                       f"this dispatch is {batch!r}")
    if rid not in (rendered_ids or ()):
        return "push:per_lead_stale", f"{rid} is not in {batch}'s newest review report"
    if status != APPROVED:
        return "push:review_pending", f"hook_status is {status!r}"
    blank = [k for k in (SV_HOOK, SV_MAGNET, SV_CONFIG) if not str(sv.get(k) or "").strip()]
    if blank:
        return "push:per_lead_invalid", f"send_vars blank: {', '.join(blank)}"
    if parse_review_email(Attio.value(person or {}, REVIEW_EMAIL)) is None:
        return "push:per_lead_invalid", ("review_email has no Subject line, an empty subject "
                                         "or an empty body")
    for k in ("email_2", "email_3"):
        problems = followup_problems(sv.get(k))
        if problems:
            return "push:per_lead_invalid", f"{k}: {', '.join(problems)}"
    magnet = str(sv.get(SV_MAGNET)).strip()
    if magnet in (sent_magnets or ()):
        return "push:magnet_already_sent", f"magnet {magnet} was already sent to {rid}"
    return None


# --------------------------------------------------------- the read-back

def _html_field():
    """smartlead.html_field (W5a, DS-4): the one conversion Smartlead's
    custom fields get. Lazy: this module never imports smartlead at load."""
    from .smartlead import html_field
    return html_field


def _lead_row(obj):
    """The single lead row out of `GET /leads/?email=` (the same defensive
    shape smartlead._lead_row_from_response reads)."""
    if isinstance(obj, dict) and isinstance(obj.get("data"), list):
        obj = obj["data"][0] if obj["data"] else None
    elif isinstance(obj, list):
        obj = obj[0] if obj else None
    return obj if isinstance(obj, dict) else None


def _read_lead(provider, email):
    reader = getattr(provider, "lead_by_email", None)
    if callable(reader):
        return reader(email)
    return provider._request("GET", "/leads/", params={"email": email})


def readback_lead(provider, email, expected: dict, *, html=None, sleep=time.sleep,
                  retry_s: float = READBACK_RETRY_S) -> dict:
    """Re-read one lead (`GET /leads/?email=`) and compare its 4 custom
    fields with the approved text: `custom_fields[email_k] ==
    html_field(plain_k)` byte for byte, `subject_1` raw. A lead not yet
    visible, or a failed read, gets one retry after `retry_s` seconds; still
    unreadable counts as a mismatch (fail closed, field 'unreadable').

    Returns {ok, field (the first mismatched, or None), fields {name:
    equal}, keys (custom_fields count), underscore_keys, error, tries}."""
    html = html or _html_field()
    want = {k: (str(expected.get(k) or "") if k == "subject_1" else html(str(expected.get(k) or "")))
            for k in PER_LEAD_VARS}
    fields, error, tries = None, None, 0
    for attempt in (1, 2):
        tries = attempt
        try:
            row = _lead_row(_read_lead(provider, email))
            got = row.get("custom_fields") if row is not None else None
            if isinstance(got, dict):
                fields, error = got, None
            else:
                error = "lead not visible"
        except Exception as e:      # noqa: BLE001: a failed read is retried, then fails closed
            error = f"read failed: {e}"[:200]
        if fields is not None:
            break
        if attempt == 1:
            sleep(retry_s)
    if fields is None:
        return {"ok": False, "field": "unreadable", "fields": {}, "keys": 0,
                "underscore_keys": [], "error": error, "tries": tries}
    equal = {k: fields.get(k) == want[k] for k in PER_LEAD_VARS}
    bad = next((k for k in PER_LEAD_VARS if not equal[k]), None)
    return {"ok": bad is None, "field": bad, "fields": equal, "keys": len(fields),
            "underscore_keys": sorted(str(k) for k in fields if str(k).startswith("_")),
            "error": None, "tries": tries}


# ------------------------------------------------ archive and review report

def archived_batches(path=None) -> dict:
    """{batch: reason} from archived-batches.json; {} when the file is
    absent. A file that is not a JSON object raises."""
    p = path or ARCHIVE_PATH
    if not os.path.exists(p):
        return {}
    with open(p) as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return data


def archive_refusal(batches, path=None):
    """The REFUSED line(s) when any batch named is archived, else None. A
    call naming several batches is refused whole. An unreadable archive file
    refuses too (fail closed)."""
    p = path or ARCHIVE_PATH
    try:
        arch = archived_batches(p)
    except Exception as e:      # noqa: BLE001
        return f"REFUSED: {os.path.basename(p)} unreadable ({e}); nothing read or sent"
    lines = [f"REFUSED: {b} is archived ({arch[b]}); nothing read or sent"
             for b in dict.fromkeys(batches or ()) if b in arch]
    return "\n".join(lines) or None


def review_report(batch, directory=None):
    """(path, report dict, problem) for the batch's newest applied review
    report; problem is None, 'missing' or 'partial' (a render that crashed,
    or a report with no renders list)."""
    from . import report as report_mod
    path = report_mod.newest("review", batch, directory=directory)
    if not path:
        return None, None, "missing"
    try:
        d = report_mod.load(path)
    except Exception:       # noqa: BLE001: an unreadable report is no report
        return path, None, "partial"
    renders = ((d.get("report") or {}).get("review") or {}).get("renders")
    if d.get("partial") or not isinstance(renders, list):
        return path, d, "partial"
    return path, d, None


def rendered_ids(d) -> set:
    """Every person who passed review in that report (any outcome)."""
    return {r["record_id"] for r in d["report"]["review"]["renders"] if r.get("record_id")}


def gate(plan_date, batches, *, runs="tools/planner/runs", directory=None,
         archive_path=None) -> tuple[int, list[str]]:
    """dispatch.sh's two refusals, before any dry run: an archived batch
    (the whole call), and a batch whose routing has per-lead picks but no
    complete applied review report. (exit code, lines)."""
    refusal = archive_refusal(batches, archive_path)
    if refusal:
        return 2, refusal.split("\n")
    lines, code = [], 0
    for b in batches:
        path = os.path.join(runs, f"{plan_date}-{b}-final-routing.json")
        try:
            with open(path) as f:
                routing = json.load(f)
        except (OSError, ValueError):
            lines.append(f"{b}: no readable {path}")
            continue
        if not routing_has_per_lead(routing):
            lines.append(f"{b}: no per-lead picks")
            continue
        rpath, d, problem = review_report(b, directory)
        if problem:
            code = 2
            lines.append(REVIEW_REFUSAL.format(batch=b))
            continue
        lines.append(f"{b}: review report {rpath} (renders {len(rendered_ids(d))})")
    return code, lines


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if len(argv) < 3 or argv[0] != "gate":
        print("usage: python3 -m tools.ingest.sales_send gate <plan_date> <batch>...",
              file=sys.stderr)
        return 1
    code, lines = gate(argv[1], argv[2:])
    for line in lines:
        print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())
