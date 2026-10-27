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

WPL3 Unit 1 adds a SECOND, independent pure parser below (`parse_linkedin*`)
for the LinkedIn copy doc (`LINKEDIN_COPY_DOC`, the approved October copy
since 2026-10-08; first written for `linkedin-sequences-2026-09-16.md`) — a different doc
shape entirely: `## ` headings (not `### `), no config table, no `Subject:`
lines, no A/B variants, fenced blocks labelled `**Request**`/`**Message N**`,
tokens already snake_case. It shares only `scan_tokens` (widened with
optional `known`/`unfillable` keywords, defaults unchanged) and
`CopyDocError` with the Smartlead-doc parser above; nothing else is reused,
and nothing new here changes an existing function's behaviour or dataclass.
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

# The per-pick send variables (research-driven allocation, 2026-10-05): the
# planner's WALK_FACT_NAMES, written to the person's `send_vars` by the
# review render and expanded into the lead's custom variables at dispatch.
# test_copy_doc pins this to tools.planner.models.WALK_FACT_NAMES and
# tools.ingest.dispatch.PICK_VARS, so a new send variable is added once there
# and the test names every place that must agree.
PICK_VAR_TOKENS: tuple[str, ...] = ("listing_category", "listing_name", "listing_days",
                                    "l3_first_name")

# The sales hook x magnet redesign's per-lead variables (phase 1,
# `loops/sales-hook-magnet/`, F14): one subject and three bodies, written
# per PERSON (a hook line plus a magnet line the writer/verifier pipeline
# produces, never per-campaign copy). `sales_send.PER_LEAD_VARS`
# (`tools/ingest/sales_send.py`, W4) is pinned equal to this tuple by
# test_copy_doc, so the two single-source-of-truth lists can never drift.
PER_LEAD_TOKENS: tuple[str, ...] = ("subject_1", "email_1", "email_2", "email_3")

# Tokens a pushed lead actually carries once (a) has run.
KNOWN_TOKENS: frozenset[str] = frozenset({
    "first_name", "last_name", "company_name", "email", "location", "outreach_hook",
    *PICK_VAR_TOKENS, *PER_LEAD_TOKENS,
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


def scan_tokens(text: str, *, known: frozenset = KNOWN_TOKENS,
                 unfillable: frozenset = UNFILLABLE_TOKENS
                 ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Runs AFTER (a) and (b). Buckets every `{{...}}` token in `text` into
    (known, unmapped, unfillable), each de-duplicated in first-seen order.
    `unmapped` is what `--validate` flags as "outside the known set".

    `known`/`unfillable` default to the Smartlead-doc tables so every
    existing caller behaves exactly as before; the LinkedIn parser passes
    `known=LINKEDIN_KNOWN_TOKENS` to accept `sender_first_name` without
    changing what the Smartlead path calls unmapped."""
    known_out: list[str] = []
    unmapped_out: list[str] = []
    unfillable_out: list[str] = []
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
        if name in known:
            known_out.append(name)
        elif name in unfillable:
            unfillable_out.append(name)
        else:
            unmapped_out.append(name)
    return tuple(known_out), tuple(unmapped_out), tuple(unfillable_out)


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


def uses_per_lead_copy(spec: CampaignSpec) -> bool:
    """DS-3: True when `spec`'s tab-required vars are exactly the 4
    per-lead variables (`PER_LEAD_TOKENS`) — a sales hook x magnet
    campaign, never one of the research-driven rows above that fill
    `firstName`/`listing_name`/`outreach_hook` per pick. `campaign_
    reconcile.apply_actions` reads this on a fresh create to decide
    whether the row needs the live sender pool assigned immediately
    (these 4 rows have no later WP13 sender pass) rather than left at 0
    senders like every other fresh create.

    `sales_send.uses_per_lead_copy(copy_required_vars)` (W4) answers the
    same question from a bare `required_vars` tuple, without importing
    this module — the dispatch/review/preflight path takes it that way
    so `tools/ingest/sales_send.py` stays Lambda-safe with no `copy_doc`
    import. The two must agree: test_copy_doc pins the set comparison
    identical between them."""
    return set(spec.required_vars) == set(PER_LEAD_TOKENS)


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


# =================================================================== WPL3 U1
# The LinkedIn copy doc — a SIBLING parser, not a reuse of
# `_parse_section`. See the module docstring for why: no config table, no
# `Subject:` lines, no A/B variants, `## ` (not `### `) headings, fenced
# blocks labelled `**Request**`/`**Message N**`, already-snake_case tokens.
# Nothing above this banner is changed by anything below it.

# The approved October copy (Luka, 2026-10-08): 12 sections, podcast /
# mentorship / sales x luka / mahan x note / no-note. The 2026-09-16 doc
# (`linkedin-sequences-2026-09-16.md`) is history only.
LINKEDIN_COPY_DOC = "context/strategy/linkedin-copy-2026-10.md"

# `sender_first_name` is known ONLY on the LinkedIn path — never added to
# KNOWN_TOKENS itself, or an unmapped Smartlead token would silently become
# "known" everywhere.
LINKEDIN_KNOWN_TOKENS: frozenset[str] = KNOWN_TOKENS | {"sender_first_name"}

LINKEDIN_NOTE_MAX = 280        # Our own connection-note rule, the same 280 the LinkedIn
                                # engine enforces at pre-flight (render_linkedin.NOTE_MAX_OURS,
                                # 12-linkedin-engine-prd.md §7.3 rule 6), stricter than the
                                # platform's 300 checked at load. This used to read 300,
                                # matching decisions.md 2026-09-16 18:16's "300-character
                                # note request" line. The parser never enforces it — it
                                # reports `LinkedInSpec.note_chars` and a caller compares.
LINKEDIN_DEFAULT_DELAYS: tuple[int, ...] = (3, 7)   # days AFTER the previous message
LINKEDIN_REQUEST = "request"
LINKEDIN_MESSAGE = "message"

# WPU8 U1 — a slot may carry this many total bodies (variant 1, the
# existing primary fenced block, plus up to two more pre-approved
# alternatives). See the module docstring addendum below this banner's
# sibling section for the full design; this constant is the one machine
# limit on "how many," everything else about a variant's CONTENT is a
# copy-review rule enforced by Luka in the Google Doc, never by this parser.
LINKEDIN_MAX_VARIANTS = 3

# Split on `## ` (two hashes). This doc never uses `### `, so there is no
# ambiguity with the Smartlead doc's `_SECTION_SPLIT_RE` above.
_LI_SECTION_SPLIT_RE = re.compile(r"(?m)^## ")

# A block label: **Request** or **Message N**, optionally carrying the
# doc's own "(+N days)" annotation on the SAME heading it appears on.
_LI_LABEL_RE = re.compile(
    r"(?m)^\*\*(Request|Message\s+(\d+))(?:\s*\(\+\s*(\d+)\s*days?\))?\*\*\s*$"
)

# The first fenced block after a label. Content is everything between the
# opening fence's newline and the closing fence, verbatim.
_LI_FENCE_RE = re.compile(r"```[^\n]*\n(.*?)```", re.DOTALL)

# A variant sub-label INSIDE a slot's own segment: `**Variant 2**`, on its
# own line, nothing else. Deliberately requires whitespace then a digit
# right after "Variant" — the real doc's per-campaign descriptor line
# (`**Variant:** L3 Ops, sales-general, no-note`) has a colon there
# instead, and a colon is not `\s+\d+`, so it can never match this regex.
_LI_VARIANT_LABEL_RE = re.compile(r"(?m)^\*\*Variant\s+(\d+)\*\*\s*$")

# Today's doc literally: "(blank — no note, plain connection request)".
_LI_BLANK_RE = re.compile(r"^\(\s*blank\b.*\)$", re.IGNORECASE | re.DOTALL)

_LI_APPROVED_RE = re.compile(
    r"(?mi)^\s*(?:[-*]\s*)?(?:\*\*)?Approved?(?:\*\*)?\s*:\s*(?:\*\*)?\s*"
    r"([^*\n]+?)\s*(?:\*\*)?\s*$"
)

_LI_APPROVED_TRUE_VALUES = {"yes", "y", "approved"}


@dataclass(frozen=True)
class LinkedInMessage:
    kind: str               # LINKEDIN_REQUEST | LINKEDIN_MESSAGE
    index: int               # 0 for the request, then 1, 2, 3 …
    body: str                # verbatim, {{token}} spelling, "" for a no-note request
    delay_after_days: int    # OUR after-semantics: days to wait AFTER this step; last step 0
    delay_explicit: bool     # True when the heading carried "(+N days)"
    bodies: tuple[str, ...] = ()  # WPU8 U1: (body, *variants) — bodies[0] IS body, always;
                              # a slot with no `**Variant N**` label is (body,), unchanged
                              # from every doc written before this field existed. Defaults
                              # to () so a hand-built caller that only cares about `body`
                              # keeps working; __post_init__ below resolves the empty
                              # default to (body,) so bodies[0] == body always holds.

    def __post_init__(self) -> None:
        if not self.bodies:
            object.__setattr__(self, "bodies", (self.body,))


@dataclass(frozen=True)
class LinkedInSpec:
    name: str                       # the `## ` heading = the tab name = the join key
    approved: bool | None            # True = "yes"; False = an explicit non-yes; None = no marker
    approval_note: str               # the marker's verbatim value, "" when absent
    messages: tuple[LinkedInMessage, ...]   # request first, then message 1..n
    note_chars: int                  # max(len(b) for b in messages[0].bodies) — the
                                       # longest variant, so the load-time length gate
                                       # (campaign_reconcile.py) catches an over-long
                                       # request variant, not just bodies[0]
    has_note: bool                   # any(b.strip() for b in messages[0].bodies)
    copy_pending: bool
    known_tokens: tuple[str, ...]
    unmapped_tokens: tuple[str, ...]
    unfillable_tokens: tuple[str, ...]
    delays_defaulted: bool           # any message delay came from LINKEDIN_DEFAULT_DELAYS
    variant_counts: tuple[int, ...] = ()  # WPU8 U1: len(m.bodies) per message, request
                                       # first — parallel to `messages`. Defaults to () so
                                       # a hand-built spec (real parser output always fills
                                       # it) keeps working; __post_init__ derives it from
                                       # `messages` when left empty.

    def __post_init__(self) -> None:
        if not self.variant_counts and self.messages:
            object.__setattr__(
                self, "variant_counts", tuple(len(m.bodies) for m in self.messages)
            )


def _li_fence_body(segment: str) -> str | None:
    """The first fenced block's content in `segment`, or None if there is
    none. Body normalisation only: drop one leading blank line if present,
    rstrip trailing whitespace. Bullet lines after the closing fence (the
    doc's own `- chars: …` / `- words: …` / `- variables: …`) are outside
    `segment`'s first-fence match and so are never read at all."""
    m = _LI_FENCE_RE.search(segment)
    if not m:
        return None
    raw = m.group(1)
    if raw.startswith("\n"):
        raw = raw[1:]  # one leading blank line inside the fence, if present
    return raw.rstrip()


def _li_segment_after(label: re.Match, all_labels: list[re.Match], chunk: str) -> str:
    """Text from the end of `label`'s heading line to the start of the next
    label in `all_labels` (or the end of `chunk`)."""
    later = [m.start() for m in all_labels if m.start() > label.start()]
    end = min(later) if later else len(chunk)
    return chunk[label.end():end]


def _li_extract_body(name: str, label: re.Match, label_repr: str, *,
                      is_request: bool, all_labels: list[re.Match], chunk: str) -> str:
    segment = _li_segment_after(label, all_labels, chunk)
    raw = _li_fence_body(segment)
    if raw is None:
        raise CopyDocError(f"{name}: {label_repr} has no fenced body")
    stripped = raw.strip()
    if _LI_BLANK_RE.match(stripped):
        if not is_request:
            raise CopyDocError(f"{name}: the blank placeholder used in a Message block")
        return ""
    if stripped == "":
        return ""
    return raw


def _li_variant_bodies(name: str, label_repr: str, segment: str) -> tuple[str, ...]:
    """WPU8 U1. Every `**Variant N**` body in `segment`, N ascending from 2
    — a slot's OWN alternative bodies, never including the primary (variant
    1, already read elsewhere as the segment's first fence, before any
    `**Variant**` label ever appears). Each variant's body is the first
    fenced block after its own label and before the next `**Variant**`
    label, or the end of `segment` — `segment` is already bounded to the
    next top-level `**Request**`/`**Message N**` label by
    `_li_segment_after`, so a missing fence here can never accidentally
    read the NEXT slot's own body instead.

    Raises the three closed defects that are shape-only, checkable from
    this slot's labels and fences alone (the two that need to compare a
    variant's CONTENT against the primary body live in
    `_li_collect_bodies`, below, since this function never sees the
    primary): a repeated `N`, a label with no fence after it, more than
    `LINKEDIN_MAX_VARIANTS` bodies total (the primary counted in), or
    numbers not contiguous starting at 2. Returns `()` for a slot with no
    `**Variant**` label at all — the backward-compatible, single-body
    case every doc written before this unit existed still parses as."""
    matches = list(_LI_VARIANT_LABEL_RE.finditer(segment))
    if not matches:
        return ()

    bodies_by_num: dict[int, str] = {}
    for i, vm in enumerate(matches):
        num = int(vm.group(1))
        if num in bodies_by_num:
            raise CopyDocError(
                f"{name}: {label_repr} has two **Variant {num}** labels"
            )
        start = vm.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(segment)
        body = _li_fence_body(segment[start:end])
        if body is None:
            raise CopyDocError(
                f"{name}: {label_repr} **Variant {num}** has no fenced body"
            )
        bodies_by_num[num] = body

    total = 1 + len(bodies_by_num)  # the primary (variant 1) plus these
    if total > LINKEDIN_MAX_VARIANTS:
        raise CopyDocError(
            f"{name}: {label_repr} carries {total} bodies, more than "
            f"LINKEDIN_MAX_VARIANTS ({LINKEDIN_MAX_VARIANTS})"
        )

    nums = sorted(bodies_by_num)
    if nums != list(range(2, 2 + len(nums))):
        raise CopyDocError(
            f"{name}: {label_repr} variant numbers not contiguous from 2: {nums}"
        )

    return tuple(bodies_by_num[num] for num in nums)


def _li_collect_bodies(name: str, label_repr: str, primary_body: str,
                        segment: str) -> tuple[str, ...]:
    """WPU8 U1. The slot's full `bodies` tuple: `(primary_body, *variants)`
    when `segment` carries `**Variant N**` labels, or just `(primary_body,)`
    when it carries none — `bodies[0] == primary_body` always, matching
    `LinkedInMessage.body`'s own invariant, and for the no-variant case this
    is a bare 1-tuple wrap that changes nothing about any doc written
    before this unit existed.

    Applies the two closed defects `_li_variant_bodies` cannot check, since
    they compare a variant against the PRIMARY body (or against each
    other) rather than being visible from the labels and fences alone: a
    variant is refused outright on a blank (no-note) slot — there is
    nothing for "meaning-preserving alternative" to mean when the primary
    is empty — a variant whose known-token set (via `scan_tokens`,
    `LINKEDIN_KNOWN_TOKENS`) disagrees with variant 1's, which is the one
    machine check standing in for "the variants stay meaning-preserving in
    the way that matters downstream" (the PRD's own phrase: it guarantees
    `render_linkedin`'s exclusion gates reach the same verdict whichever
    variant a person draws), and a variant byte-identical to another body
    already in the slot, which is never a real alternative."""
    variants = _li_variant_bodies(name, label_repr, segment)
    if not variants:
        return (primary_body,)

    if primary_body == "":
        raise CopyDocError(
            f"{name}: {label_repr} is blank but carries a variant"
        )

    bodies = (primary_body,) + variants
    seen: list[str] = []
    for i, body in enumerate(bodies, start=1):
        if body in seen:
            raise CopyDocError(
                f"{name}: {label_repr} variant {i} is byte-identical to "
                f"another body in the same slot"
            )
        seen.append(body)

    base_known, base_unmapped, base_unfillable = scan_tokens(
        primary_body, known=LINKEDIN_KNOWN_TOKENS)
    base_set = frozenset(base_known) | frozenset(base_unmapped) | frozenset(base_unfillable)
    for i, body in enumerate(bodies[1:], start=2):
        known, unmapped, unfillable = scan_tokens(body, known=LINKEDIN_KNOWN_TOKENS)
        variant_set = frozenset(known) | frozenset(unmapped) | frozenset(unfillable)
        if variant_set != base_set:
            raise CopyDocError(
                f"{name}: {label_repr} variant {i}'s token set differs "
                f"from variant 1's"
            )

    return bodies


def _parse_linkedin_section(name: str, chunk: str) -> LinkedInSpec:
    labels = list(_LI_LABEL_RE.finditer(chunk))
    request_matches = [m for m in labels if m.group(1) == "Request"]
    message_matches = [m for m in labels if m.group(1) != "Request"]

    if not request_matches:
        raise CopyDocError(f"{name}: no **Request** block")
    if not message_matches:
        raise CopyDocError(f"{name}: zero **Message N** blocks")

    seen_labels: set[str] = set()
    for m in labels:
        ident = "request" if m.group(1) == "Request" else f"message{m.group(2)}"
        if ident in seen_labels:
            raise CopyDocError(
                f"{name}: two blocks with the same label ({m.group(1).strip()})"
            )
        seen_labels.add(ident)

    nums = sorted(int(m.group(2)) for m in message_matches)
    if nums != list(range(1, len(nums) + 1)):
        raise CopyDocError(f"{name}: message numbers not contiguous from 1: {nums}")

    req_m = request_matches[0]
    request_body = _li_extract_body(
        name, req_m, "Request", is_request=True, all_labels=labels, chunk=chunk
    )
    request_segment = _li_segment_after(req_m, labels, chunk)
    request_bodies = _li_collect_bodies(name, "Request", request_body, request_segment)

    message_matches_sorted = sorted(message_matches, key=lambda m: int(m.group(2)))
    message_bodies: dict[int, str] = {}
    message_bodies_full: dict[int, tuple[str, ...]] = {}
    message_explicit_days: dict[int, int | None] = {}
    for m in message_matches_sorted:
        num = int(m.group(2))
        body = _li_extract_body(
            name, m, f"Message {num}", is_request=False, all_labels=labels, chunk=chunk
        )
        segment = _li_segment_after(m, labels, chunk)
        message_bodies[num] = body
        message_bodies_full[num] = _li_collect_bodies(
            name, f"Message {num}", body, segment
        )
        message_explicit_days[num] = int(m.group(3)) if m.group(3) else None

    n = len(message_bodies)

    known_acc: list[str] = []
    unmapped_acc: list[str] = []
    unfillable_acc: list[str] = []
    seen_tok: set[str] = set()
    copy_pending = False

    def _accumulate(body: str) -> None:
        nonlocal copy_pending
        if COPY_PENDING in body:
            copy_pending = True
        known, unmapped, unfillable = scan_tokens(body, known=LINKEDIN_KNOWN_TOKENS)
        for tok in known:
            if tok not in seen_tok:
                seen_tok.add(tok)
                known_acc.append(tok)
        for tok in unmapped:
            if tok not in seen_tok:
                seen_tok.add(tok)
                unmapped_acc.append(tok)
        for tok in unfillable:
            if tok not in seen_tok:
                seen_tok.add(tok)
                unfillable_acc.append(tok)

    # WPU8 U1: every body in every slot, not just bodies[0] — a token that
    # only shows up in variant 2 or 3 must still surface in the spec's own
    # accumulated tokens, and copy_pending must still fire off a variant
    # that carries COPY PENDING even when variant 1 does not.
    for body in request_bodies:
        _accumulate(body)
    for num in range(1, n + 1):
        for body in message_bodies_full[num]:
            _accumulate(body)

    messages: list[LinkedInMessage] = [
        LinkedInMessage(kind=LINKEDIN_REQUEST, index=0, body=request_body,
                         delay_after_days=0, delay_explicit=False,
                         bodies=request_bodies)
    ]
    delays_defaulted = False
    for i in range(1, n + 1):
        if i == n:
            delay, explicit = 0, False  # the last message never carries a wait
        else:
            next_days = message_explicit_days.get(i + 1)
            if next_days is not None:
                delay, explicit = next_days, True
            else:
                default_idx = i - 1
                delay = LINKEDIN_DEFAULT_DELAYS[default_idx] \
                    if default_idx < len(LINKEDIN_DEFAULT_DELAYS) else 0
                explicit = False
                delays_defaulted = True
        messages.append(LinkedInMessage(
            kind=LINKEDIN_MESSAGE, index=i, body=message_bodies[i],
            delay_after_days=delay, delay_explicit=explicit,
            bodies=message_bodies_full[i],
        ))

    approved: bool | None = None
    approval_note = ""
    am = _LI_APPROVED_RE.search(chunk)
    if am:
        approval_note = am.group(1).strip()
        approved = approval_note.lower() in _LI_APPROVED_TRUE_VALUES

    return LinkedInSpec(
        name=name,
        approved=approved,
        approval_note=approval_note,
        messages=tuple(messages),
        note_chars=max(len(b) for b in messages[0].bodies),
        has_note=any(b.strip() for b in messages[0].bodies),
        copy_pending=copy_pending,
        known_tokens=tuple(known_acc),
        unmapped_tokens=tuple(unmapped_acc),
        unfillable_tokens=tuple(unfillable_acc),
        delays_defaulted=delays_defaulted,
        variant_counts=tuple(len(m.bodies) for m in messages),
    )


def _li_split_sections(text: str):
    """Yields (name, chunk) for every `## ` chunk whose first line starts
    with `li/`; everything else (the `# ` title, the preamble, any other
    `## ` block) is silently discarded — except a heading with no name at
    all, which always raises, strict or lenient, because there is nothing
    to file it under."""
    for chunk in _LI_SECTION_SPLIT_RE.split(text)[1:]:
        cut = chunk.find("\n## ")
        if cut != -1:
            chunk = chunk[:cut]
        first_line = chunk.split("\n", 1)[0].strip()
        if not first_line:
            raise CopyDocError("a '## ' heading with no campaign name")
        if not first_line.startswith("li/"):
            continue
        yield first_line, chunk


def parse_linkedin_text(text: str) -> dict[str, LinkedInSpec]:
    """All-or-nothing: one malformed `li/…` section raises and nothing
    comes back. Mirrors `parse_text`'s contract on the Smartlead doc."""
    specs: dict[str, LinkedInSpec] = {}
    for name, chunk in _li_split_sections(text):
        specs[name] = _parse_linkedin_section(name, chunk)
    return specs


def parse_linkedin(path: str = LINKEDIN_COPY_DOC) -> dict[str, LinkedInSpec]:
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    return parse_linkedin_text(text)


def parse_linkedin_text_lenient(text: str) -> tuple[dict[str, LinkedInSpec], dict[str, str]]:
    """Mirrors `parse_text_lenient` exactly: one malformed section is
    caught and recorded by name in the second dict, the rest still come
    back; a `## ` heading with no name still raises even here."""
    specs: dict[str, LinkedInSpec] = {}
    errors: dict[str, str] = {}
    for name, chunk in _li_split_sections(text):
        try:
            specs[name] = _parse_linkedin_section(name, chunk)
        except CopyDocError as e:
            errors[name] = str(e)
    return specs, errors


def parse_linkedin_lenient(path: str = LINKEDIN_COPY_DOC) -> tuple[dict[str, LinkedInSpec], dict[str, str]]:
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    return parse_linkedin_text_lenient(text)


def linkedin_validate_lines(specs: dict[str, LinkedInSpec]) -> list[str]:
    lines: list[str] = []
    for name, spec in specs.items():
        delays = [m.delay_after_days for m in spec.messages]
        variants = list(spec.variant_counts)
        approved_str = ("unmarked" if spec.approved is None
                         else "yes" if spec.approved else "no")
        unmapped = ", ".join(spec.unmapped_tokens) if spec.unmapped_tokens else "-"
        unfillable = ", ".join(spec.unfillable_tokens) if spec.unfillable_tokens else "-"
        lines.append(
            f"{name} · steps={len(spec.messages)} "
            f"· note={'y' if spec.has_note else 'n'}({spec.note_chars}) "
            f"· approved={approved_str} · delays={delays} "
            f"· variants={variants} "
            f"· unmapped={unmapped} · unfillable={unfillable}"
        )
    return lines


def main(argv: list[str] | None = None) -> int:
    """`--validate <path>`: parse PATH and print one line per campaign, a
    human sanity check with zero writes and zero network. Exits 0 only when
    nothing raised and no unmapped token was found anywhere. `--linkedin`
    switches the whole command to the LinkedIn doc and parser;
    without it, behaviour is byte-identical to before this flag existed."""
    ap = argparse.ArgumentParser(prog="copy_doc")
    # `nargs="?"`: a bare `--validate` (no PATH) parses the default doc, so
    # `--linkedin --validate` checks LINKEDIN_COPY_DOC (2026-10-08).
    ap.add_argument("--validate", metavar="PATH", nargs="?", const=None, default=None,
                     help=f"doc to parse (default: {COPY_DOC}, or "
                          f"{LINKEDIN_COPY_DOC} with --linkedin)")
    ap.add_argument("--linkedin", action="store_true",
                     help="parse the LinkedIn sequence doc instead")
    args = ap.parse_args(argv)

    if args.linkedin:
        path = args.validate if args.validate is not None else LINKEDIN_COPY_DOC
        try:
            specs = parse_linkedin(path)
        except (CopyDocError, OSError) as e:
            print(f"CopyDocError: {e}", file=sys.stderr)
            return 1

        for line in linkedin_validate_lines(specs):
            print(line)

        any_unmapped = any(spec.unmapped_tokens for spec in specs.values())
        print(f"{len(specs)} campaigns parsed"
              + (", UNMAPPED TOKEN FOUND" if any_unmapped else ", clean"))
        return 1 if any_unmapped else 0

    path = args.validate if args.validate is not None else COPY_DOC
    try:
        specs = parse(path)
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
