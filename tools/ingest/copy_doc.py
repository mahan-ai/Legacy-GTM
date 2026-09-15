"""
copy_doc.py — a PURE parser for `context/strategy/campaign-copy-review-2026-09-15.md`
(design section 3.2), the verbatim source of all 35 campaigns' copy and
config for the Smartlead migration (WP12, Package 3).

No network, no writes, no import of `smartlead.py`, `campaign_reconcile.py`,
`dispatch.py` or `provider.py` — this module is independently testable and
importable by the reconciler without a cycle. Everything here is a pure
function over text; `parse()` is the only thing that touches a filesystem,
and only to read.

Three transformations happen on the way in, and only these (design §3.2):

  (a) `rename_variables` — {{firstName}}/{{lastName}}/{{companyName}} ->
      {{first_name}}/{{last_name}}/{{company_name}}, mechanically, via
      `VAR_RENAMES`. Never per-campaign, never by hand.
  (b) `strip_signature` — drops the dead `{{accountSignature}}` token (and
      any token in `SIGNATURE_TOKENS`); never invents a replacement. The
      real `signature` is meant to be set on each mailbox by WP13 — nothing
      in this module can confirm that happened, so `CampaignSpec.
      signature_stripped` records whether (b) actually found and dropped a
      token, letting `campaign_reconcile.copy_stage` flag
      `copy:signature_stripped` per campaign instead of that fact vanishing
      silently the moment the token is deleted (WP12 review, 2026-09-15).
  (c) nothing — `{{personalization}}` (and anything else in
      `UNFILLABLE_TOKENS`) is carried across exactly as written. It is
      reported, never filled and never stripped.

`scan_tokens` runs AFTER (a) and (b), over the already-transformed text, and
buckets every `{{...}}` it finds into known / unmapped / unfillable.

Two ways to read the whole doc: `parse`/`parse_text` are all-or-nothing —
one malformed `### ` section raises and nothing comes back, for a caller
that wants the doc trustworthy or not at all (the `--validate` CLI).
`parse_lenient`/`parse_text_lenient` isolate each section instead, so a
single bad campaign never costs the other 34 (`campaign_reconcile.
copy_stage`, WP12 review, 2026-09-15) — see their docstrings.
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass

COPY_DOC = "context/strategy/campaign-copy-review-2026-09-15.md"

# (a) — the one rename table. Applied to every subject, every body, and to
# `required_vars`. Never hand-edited per campaign.
VAR_RENAMES: dict[str, str] = {
    "firstName": "first_name",
    "lastName": "last_name",
    "companyName": "company_name",
}

# (b) — tokens with no lead-side value at all; they render on the vendor's
# side (or, post-migration, on the mailbox). Dropped, never replaced.
SIGNATURE_TOKENS: frozenset[str] = frozenset({"accountSignature"})

# Tokens a pushed lead actually carries once (a) has run.
KNOWN_TOKENS: frozenset[str] = frozenset({
    "first_name", "last_name", "company_name", "email", "location", "outreach_hook",
})

# (c) — no Attio attribute can fill these. Carried across unchanged.
UNFILLABLE_TOKENS: frozenset[str] = frozenset({"personalization"})

COPY_PENDING = "COPY PENDING"

VAR_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")

# The three status spellings this doc uses, verbatim -> our own vocabulary.
# Anything else is `unknown` — never a guessed default.
_STATUS_MAP: dict[str, str] = {
    "Draft (0)": "draft",
    "Active (1)": "active",
    "Paused (2)": "paused",
}

_SECTION_SPLIT_RE = re.compile(r"(?m)^### ")
_FIELD_ROW_RE = re.compile(r"^\|\s*([^|]+?)\s*\|\s*(.*?)\s*\|$")
_TABLE_START_RE = re.compile(r"(?m)^\|\s*field\s*\|\s*value\s*\|\s*$")
_STEP_HEADER_RE = re.compile(r"(?m)^\*\*Step\s+(\d+)\*\*\s*\(delay\s+(\d+)d\)\s*$")
_VARIANT_RE = re.compile(r"_Variant\s+\d+_\s*\n```\n(.*?)\n```", re.DOTALL)
_INSTANTLY_ID_RE = re.compile(r"Instantly id:\s*`([^`]*)`")
_TAB_ROW_RE = re.compile(r"Tab row\s+(\d+)")
_DELAYS_RE = re.compile(r"^\[(.*)\]$")
_SCHEDULE_RE = re.compile(r"^(\d{2}:\d{2})–(\d{2}:\d{2})\s*/\s*(.+)$")
_EMPTY_VALUES = {"", "(none)", "(none listed)", "none"}


class CopyDocError(ValueError):
    """A `###` section is malformed enough that a half-built spec would be
    worse than none. `parse`/`parse_text` never return a partial result —
    they raise, naming the offending section."""


@dataclass(frozen=True)
class DocVariant:
    subject: str
    body: str


@dataclass(frozen=True)
class DocStep:
    delay_after_days: int  # OUR after-semantics, verbatim from the doc
    variants: tuple[DocVariant, ...]


@dataclass(frozen=True)
class CampaignSpec:
    name: str                      # the ### heading = the tab `name` = the join key
    instantly_id: str | None       # from the "Instantly id: `...`" line — REPORTING ONLY
    tab_row: int | None            # from "Tab row N"
    status: str                    # draft|active|paused|completed|stopped|unknown
    sender_count: int              # the doc records a COUNT, not emails
    bcc_list: tuple[str, ...]
    text_only: bool
    daily_limit: int
    email_gap: int
    delays: tuple[int, ...]        # per step, verbatim, already in OUR after-semantics
    schedule_start: str            # "09:00"
    schedule_end: str              # "18:00"
    timezone: str                  # "America/Detroit"
    required_vars: tuple[str, ...]  # RENAMED through VAR_RENAMES
    steps: tuple[DocStep, ...]
    copy_pending: bool
    unmapped_tokens: tuple[str, ...]
    unfillable_tokens: tuple[str, ...]
    signature_stripped: bool       # True iff (b) actually dropped a token somewhere
                                    # in this campaign — set BEFORE strip_signature
                                    # runs, since the token is gone afterward. Lets
                                    # a caller (campaign_reconcile.copy_stage) flag
                                    # `copy:signature_stripped` instead of it being
                                    # permanently unreachable (WP12 review finding,
                                    # 2026-09-15).


# ---------------------------------------------------------------- (a)(b)(c)

def rename_variables(text: str) -> str:
    """(a) {{firstName}} -> {{first_name}} etc, mechanically, from
    `VAR_RENAMES`. Tolerates inner whitespace ({{ firstName }}). Anything
    not in the table passes through unchanged — this is also how (c)
    survives: `{{personalization}}` is never a key in `VAR_RENAMES`."""
    def _sub(m: re.Match) -> str:
        name = m.group(1)
        return "{{" + VAR_RENAMES.get(name, name) + "}}"
    return VAR_RE.sub(_sub, text)


def strip_signature(text: str) -> str:
    """(b) Delete every `SIGNATURE_TOKENS` token. If removing it leaves its
    line empty or whitespace-only, delete that line too — a line untouched
    by a signature token is never touched at all, including a line that was
    already blank. Collapse any resulting run of blank lines to at most
    one, then rstrip the whole body. Never reflows, never rewords, never
    substitutes a replacement."""
    def _drop(m: re.Match) -> str:
        return "" if m.group(1) in SIGNATURE_TOKENS else m.group(0)

    kept_lines: list[str] = []
    for line in text.split("\n"):
        tokens_here = VAR_RE.findall(line)
        has_signature = any(t in SIGNATURE_TOKENS for t in tokens_here)
        if not has_signature:
            kept_lines.append(line)
            continue
        cleaned = VAR_RE.sub(_drop, line)
        if cleaned.strip() == "":
            continue  # the line existed only for the token; drop it
        kept_lines.append(cleaned)

    collapsed: list[str] = []
    for line in kept_lines:
        if line.strip() == "" and collapsed and collapsed[-1].strip() == "":
            continue  # collapse a run of blank lines to one
        collapsed.append(line)

    return "\n".join(collapsed).rstrip()


def _has_signature_token(text: str) -> bool:
    """Whether `text` carries a `SIGNATURE_TOKENS` token — checked BEFORE
    `strip_signature` runs, since that is the only moment the token is
    still there to see. This is `signature_stripped`'s only source: nothing
    downstream can recover it once (b) has already deleted the token and
    its line."""
    return any(t in SIGNATURE_TOKENS for t in VAR_RE.findall(text))


def scan_tokens(text: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Runs AFTER (a) and (b). Buckets every `{{...}}` token in `text` into
    (known, unmapped, unfillable), each de-duplicated in first-seen order.
    `unmapped` is what `--validate` flags as "outside the known set"."""
    known: list[str] = []
    unmapped: list[str] = []
    unfillable: list[str] = []
    seen: set[str] = set()
    for m in VAR_RE.finditer(text):
        name = m.group(1)
        if name in seen:
            continue
        seen.add(name)
        assert name not in VAR_RENAMES, (
            f"token {name!r} is still spelled its old name after "
            f"rename_variables — this is a parser bug, not doc data"
        )
        if name in KNOWN_TOKENS:
            known.append(name)
        elif name in UNFILLABLE_TOKENS:
            unfillable.append(name)
        else:
            unmapped.append(name)
    return tuple(known), tuple(unmapped), tuple(unfillable)


def rename_required_vars(vars_: tuple[str, ...]) -> tuple[str, ...]:
    """The tab's `required vars` line is written in Instantly's spelling
    too; run it through the same table so `required_vars` and the copy it
    is meant to cover agree on names."""
    return tuple(VAR_RENAMES.get(v, v) for v in vars_)


# ---------------------------------------------------------------- table + step parsing

def _config_table(chunk: str) -> dict[str, str]:
    """Extracts the `| field | value |` rows into a dict. Empty if the
    section carries no such table at all — the caller decides that is
    `CopyDocError`, not this function."""
    m = _TABLE_START_RE.search(chunk)
    if not m:
        return {}
    lines = chunk[m.end():].split("\n")
    fields: dict[str, str] = {}
    for i, line in enumerate(lines):
        if i == 0:
            continue  # the |---|---| separator row
        row = _FIELD_ROW_RE.match(line)
        if not row:
            break
        fields[row.group(1)] = row.group(2)
    return fields


def _parse_int(section: str, field: str, raw: str) -> int:
    raw = raw.strip()
    if not raw:
        return 0
    try:
        return int(raw)
    except ValueError:
        raise CopyDocError(f"{section}: malformed {field!r}: {raw!r}") from None


def _parse_bool(raw: str) -> bool:
    return raw.strip().lower() == "true"


def _parse_bcc(raw: str) -> tuple[str, ...]:
    raw = raw.strip()
    if raw.lower() in _EMPTY_VALUES:
        return ()
    return tuple(p.strip() for p in raw.split(",") if p.strip())


def _parse_required_vars(raw: str) -> tuple[str, ...]:
    raw = raw.strip()
    if raw.lower() in _EMPTY_VALUES:
        return ()
    return tuple(p.strip() for p in raw.split(",") if p.strip())


def _parse_delays(section: str, raw: str) -> tuple[int, ...]:
    raw = raw.strip()
    m = _DELAYS_RE.match(raw)
    if not m:
        raise CopyDocError(f"{section}: malformed delays per step: {raw!r}")
    inner = m.group(1).strip()
    if not inner:
        return ()
    try:
        return tuple(int(x.strip()) for x in inner.split(","))
    except ValueError:
        raise CopyDocError(f"{section}: malformed delays per step: {raw!r}") from None


def _parse_schedule(section: str, raw: str) -> tuple[str, str, str]:
    m = _SCHEDULE_RE.match(raw.strip())
    if not m:
        raise CopyDocError(f"{section}: malformed schedule window/timezone: {raw!r}")
    return m.group(1), m.group(2), m.group(3).strip()


def _parse_variants(section: str, step_num: int, chunk: str) -> tuple[DocVariant, ...]:
    variants: list[DocVariant] = []
    for m in _VARIANT_RE.finditer(chunk):
        fence_lines = m.group(1).split("\n")
        subject_m = re.match(r"^Subject:\s*(.*)$", fence_lines[0])
        if not subject_m:
            raise CopyDocError(
                f"{section}: step {step_num} variant's fence does not open "
                f"with a 'Subject:' line"
            )
        subject = subject_m.group(1).rstrip()
        rest = fence_lines[1:]
        if rest and rest[0].strip() == "":
            rest = rest[1:]  # the one blank separator line
        body = "\n".join(rest)
        variants.append(DocVariant(subject=subject, body=body))
    return tuple(variants)


def _parse_steps(section: str, chunk: str) -> tuple[DocStep, ...]:
    headers = list(_STEP_HEADER_RE.finditer(chunk))
    if not headers:
        raise CopyDocError(f"{section}: no **Step** blocks found")
    steps: list[DocStep] = []
    for i, h in enumerate(headers):
        start = h.end()
        end = headers[i + 1].start() if i + 1 < len(headers) else len(chunk)
        step_num = int(h.group(1))
        delay = int(h.group(2))
        variants = _parse_variants(section, step_num, chunk[start:end])
        if not variants:
            raise CopyDocError(f"{section}: step {step_num} has zero variants")
        steps.append(DocStep(delay_after_days=delay, variants=variants))
    return tuple(steps)


def _parse_section(name: str, chunk: str) -> CampaignSpec:
    id_m = _INSTANTLY_ID_RE.search(chunk)
    instantly_id = (id_m.group(1).strip() or None) if id_m else None

    row_m = _TAB_ROW_RE.search(chunk)
    tab_row = int(row_m.group(1)) if row_m else None

    fields = _config_table(chunk)
    if not fields:
        raise CopyDocError(f"{name}: missing config table")
    if "delays per step" not in fields:
        raise CopyDocError(f"{name}: missing delays per step row")

    status = _STATUS_MAP.get(fields.get("status", "").strip(), "unknown")
    sender_count = _parse_int(name, "senders", fields.get("senders", ""))
    bcc_list = _parse_bcc(fields.get("bcc_list", ""))
    text_only = _parse_bool(fields.get("text_only", ""))
    daily_limit = _parse_int(name, "daily_limit", fields.get("daily_limit", ""))
    email_gap = _parse_int(name, "email_gap", fields.get("email_gap", ""))
    delays = _parse_delays(name, fields["delays per step"])
    schedule_start, schedule_end, timezone = _parse_schedule(
        name, fields.get("schedule window / timezone", ""))
    required_vars = rename_required_vars(
        _parse_required_vars(fields.get("required vars (tab)", "")))

    raw_steps = _parse_steps(name, chunk)
    if len(delays) != len(raw_steps):
        raise CopyDocError(
            f"{name}: delays per step has {len(delays)} entries but there "
            f"are {len(raw_steps)} **Step** blocks"
        )

    steps: list[DocStep] = []
    copy_pending = False
    signature_stripped = False
    seen_known: list[str] = []
    seen_unmapped: list[str] = []
    seen_unfillable: list[str] = []

    for step in raw_steps:
        new_variants: list[DocVariant] = []
        for variant in step.variants:
            if _has_signature_token(variant.subject) or _has_signature_token(variant.body):
                signature_stripped = True
            subject = strip_signature(rename_variables(variant.subject))
            body = strip_signature(rename_variables(variant.body))
            if COPY_PENDING in subject or COPY_PENDING in body:
                copy_pending = True
            known, unmapped, unfillable = scan_tokens(subject + "\n" + body)
            for tok in known:
                if tok not in seen_known:
                    seen_known.append(tok)
            for tok in unmapped:
                if tok not in seen_unmapped:
                    seen_unmapped.append(tok)
            for tok in unfillable:
                if tok not in seen_unfillable:
                    seen_unfillable.append(tok)
            new_variants.append(DocVariant(subject=subject, body=body))
        steps.append(DocStep(delay_after_days=step.delay_after_days,
                              variants=tuple(new_variants)))

    return CampaignSpec(
        name=name,
        instantly_id=instantly_id,
        tab_row=tab_row,
        status=status,
        sender_count=sender_count,
        bcc_list=bcc_list,
        text_only=text_only,
        daily_limit=daily_limit,
        email_gap=email_gap,
        delays=delays,
        schedule_start=schedule_start,
        schedule_end=schedule_end,
        timezone=timezone,
        required_vars=required_vars,
        steps=tuple(steps),
        copy_pending=copy_pending,
        unmapped_tokens=tuple(seen_unmapped),
        unfillable_tokens=tuple(seen_unfillable),
        signature_stripped=signature_stripped,
    )


# ---------------------------------------------------------------- top level

def parse_text(text: str) -> dict[str, CampaignSpec]:
    """Splits on `^### ` headings ONLY — `## ` lane-group titles are never
    campaigns. The heading text, stripped, is both the campaign name and
    the dict key. `parse() = open+read+parse_text, nothing else`."""
    specs: dict[str, CampaignSpec] = {}
    for chunk in _SECTION_SPLIT_RE.split(text)[1:]:
        cut = chunk.find("\n## ")
        if cut != -1:
            chunk = chunk[:cut]  # drop trailing lane headers / summary tables
        name = chunk.split("\n", 1)[0].strip()
        if not name:
            raise CopyDocError("a '### ' heading with no campaign name")
        specs[name] = _parse_section(name, chunk)
    return specs


def parse(path: str = COPY_DOC) -> dict[str, CampaignSpec]:
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    return parse_text(text)


def parse_text_lenient(text: str) -> tuple[dict[str, CampaignSpec], dict[str, str]]:
    """The same `^### ` split as `parse_text`, but one malformed section
    never takes the other 34 down with it (WP12 review, 2026-09-15).

    Each section is parsed independently: a `CopyDocError` on ONE of them
    is caught and recorded by name in the second dict, while every other,
    well-formed section still comes back in the first. `campaign_reconcile.
    copy_stage` is the only caller that needs this — a single bad section
    in a 35-campaign doc has to stop exactly that one campaign
    (`copy:malformed_section`), never every row in the tab.

    A `### ` heading with no campaign name still raises — there is no name
    to file the error under, and the strict `parse_text`/`parse` keep their
    whole-doc-or-nothing contract for every other caller (the `--validate`
    CLI, and anything that wants "this doc is entirely trustworthy or I
    don't want it")."""
    specs: dict[str, CampaignSpec] = {}
    errors: dict[str, str] = {}
    for chunk in _SECTION_SPLIT_RE.split(text)[1:]:
        cut = chunk.find("\n## ")
        if cut != -1:
            chunk = chunk[:cut]
        name = chunk.split("\n", 1)[0].strip()
        if not name:
            raise CopyDocError("a '### ' heading with no campaign name")
        try:
            specs[name] = _parse_section(name, chunk)
        except CopyDocError as e:
            errors[name] = str(e)
    return specs, errors


def parse_lenient(path: str = COPY_DOC) -> tuple[dict[str, CampaignSpec], dict[str, str]]:
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    return parse_text_lenient(text)


def validate_lines(specs: dict[str, CampaignSpec]) -> list[str]:
    lines: list[str] = []
    for name, spec in specs.items():
        variant_counts = "/".join(str(len(s.variants)) for s in spec.steps)
        unmapped = ", ".join(spec.unmapped_tokens) if spec.unmapped_tokens else "-"
        unfillable = ", ".join(spec.unfillable_tokens) if spec.unfillable_tokens else "-"
        lines.append(
            f"{name} · steps={len(spec.steps)} · variants={variant_counts} "
            f"· copy_pending={'y' if spec.copy_pending else 'n'} "
            f"· unmapped={unmapped} · unfillable={unfillable}"
        )
    return lines


def main(argv: list[str] | None = None) -> int:
    """`--validate <path>`: parse PATH and print one line per campaign, a
    human sanity check with zero writes and zero network. Exits 0 only when
    nothing raised and no unmapped token was found anywhere."""
    ap = argparse.ArgumentParser(prog="copy_doc")
    ap.add_argument("--validate", metavar="PATH", default=COPY_DOC,
                     help=f"doc to parse (default: {COPY_DOC})")
    args = ap.parse_args(argv)

    try:
        specs = parse(args.validate)
    except (CopyDocError, OSError) as e:
        print(f"CopyDocError: {e}", file=sys.stderr)
        return 1

    for line in validate_lines(specs):
        print(line)

    any_unmapped = any(spec.unmapped_tokens for spec in specs.values())
    pending = sum(1 for spec in specs.values() if spec.copy_pending)
    print(f"{len(specs)} campaigns parsed, {pending} copy_pending"
          + (", UNMAPPED TOKEN FOUND" if any_unmapped else ", clean"))
    return 1 if any_unmapped else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
