"""
render_linkedin.py — WPU8's rendering module: PRD §7.3's four rendering
rules, the post-render no-brace gate, the two-point length check, and
§7.4's deterministic variant assignment.

PURE. Python 3.14 standard library only. No network, no writes outside an
explicit report directory (the CLI's `--report-dir`, never a default that
lands anywhere but `tools/ingest/runs`). Imports from inside `tools/ingest`
are limited to `.ledger` and `.report` at module load time; `.copy_doc` is
imported ONLY inside `main()` (the CLI) — this module never depends on the
copy parser to be importable just to render a string, and never imports
`.reasons`, `dispatch.py`, `preflight.py` or `provider.py`.

WHY PYTHON, WHY HERE (decisions.md 2026-09-17 18:35, the Python/Convex
boundary; PRD §3.2). Python decides who is contacted and what the words
are; the Convex engine receives fully rendered strings and sends them
verbatim. Unipile has no template engine (research note 06 fact 21) — it
resolves nothing server-side, so whatever string this module hands the
engine is exactly what a real prospect reads, literal braces included if
we get this wrong. This module is the last place a `{{token}}` can be
caught before it becomes someone's LinkedIn inbox.

THE FOUR RENDERING RULES (PRD §7.3), in the order `render_campaign` checks
them — first hit wins, because rules 1 and 4 both say "exclude the
person" and only the order decides which reason gets reported:

  1. A hook lane (podcast, mentorship, sales since 2026-10-08) with no
     `outreach_hook` excludes the person before enrollment, never only
     before dispatch.
  2/4. A blank `company_name` or `sender_first_name` excludes the person —
     every sales/content message references the company at least once and
     every message signs off with the sender's name.
  3. The no-brace gate: after rendering, if `{{` or `}}` survives anywhere
     in the string, refuse and raise. Runs LAST, after normalisation, on
     every step including a blank request (where it trivially passes).
  2 (first_name). A missing `first_name` drops the leading
     `{{first_name}}, ` clause and capitalises what's left — never "there",
     never "friend", never any filler.

Plus §7.3 rule 5 (`normalize_outbound_text`), rule 6 (the two-point length
check — 300 at load, 280 at pre-flight, the binding gate), rule 7 (render
once, at enrollment, frozen — enforced by the CALLER never re-rendering an
already-dispatched step, not by anything in this module), and §7.4's
deterministic variant assignment (a hash of the person id alone, so a
retry of the same person picks the same variant and therefore the same
`bodyHash`/`orderKey`, PRD §3.2).
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from dataclasses import dataclass
from typing import Iterable, Mapping

from .ledger import Ledger
from .report import now_iso, write_report

# --------------------------------------------------------------- public API

# Sales joined 2026-10-08: the approved October copy opens sales message 1
# with `{{outreach_hook}}` too (context/strategy/linkedin-copy-2026-10.md),
# so every LinkedIn lane is a hook lane today.
HOOK_LANES: frozenset[str] = frozenset({"podcast", "mentorship", "sales"})

NOTE_MAX_PLATFORM = 300   # PRD §7.3 rule 6, checked at LOAD — the platform's
                           # own 300-char cap on the UNRENDERED template.
NOTE_MAX_OURS = 280       # PRD §7.3 rule 6, checked at PRE-FLIGHT, on the
                           # RENDERED text. The binding gate.

LINKEDIN_VARS = ("first_name", "company_name", "sender_first_name", "outreach_hook")

# The no-brace gate (rule 3). Runs last, after normalisation, over the
# fully rendered string — a leftover `{{` or `}}` of any kind refuses.
BRACE_RE = re.compile(r"\{\{|\}\}")

# The ONE leading clause rule 2 ever strips: `{{first_name}}, ` at
# position 0, and nowhere else. A `{{first_name}}` anywhere else with no
# value is a bug in the copy, not a data case this module patches over.
_LEAD_NAME_RE = re.compile(r"^\{\{\s*first_name\s*\}\}\s*,\s*")

# Same token shape copy_doc.VAR_RE uses (`{{ token }}`, inner whitespace
# tolerated), kept as a private, independent copy so this module never has
# to import copy_doc just to render a string.
_VAR_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")

_CAMPAIGN_RE = re.compile(r"^li/([a-z0-9-]+)/")

STEP_IDS = ("invite", "m1", "m2", "m3")


class RenderError(ValueError):
    """Raised by `render_text` on a token this module cannot safely fill —
    a variable with no non-blank value, or a brace surviving the render.
    `render_campaign` catches every one of these itself and turns it into
    a ledger stop; a caller using `render_text` directly gets the raise,
    on purpose, so it can never walk away with a braced string by
    accident."""


@dataclass(frozen=True)
class RenderInput:
    person_id: str              # the Attio people record id. THE variant hash input
    campaign_name: str          # "li/sales/L3/Ops/note"
    first_name: str | None
    company_name: str | None
    sender_first_name: str | None
    outreach_hook: str | None

    @property
    def ledger_id(self) -> str:
        return self.person_id   # ledger.row_id() picks this up


@dataclass(frozen=True)
class RenderedStep:
    step_id: str                # one of STEP_IDS
    text: str                   # rendered, normalised. "" ONLY for a no-note request
    variant_index: int
    variant_count: int
    dropped_first_name: bool


@dataclass(frozen=True)
class RenderResult:
    ok: bool
    person_id: str
    campaign_name: str
    steps: tuple[RenderedStep, ...]      # () when ok is False
    stop_reason: str | None              # a code from RENDER_STOPS, None when ok
    stop_detail: str                     # "" when ok
    flags: tuple[tuple[str, str], ...]   # (code, detail) pairs, codes from RENDER_FLAGS


# ------------------------------------------------------ the closed vocabulary
#
# tools/ingest/reasons.py is OUTSIDE this module's allowed files and is
# owned by nobody in this wave, so the vocabulary this module's stops and
# flags need is declared here instead. Of the seven codes below, the two
# reused ones are already in `reasons.REASONS['preflight']`; the five new
# ones are NOT, and WPU9 — which owns dispatch/pre-flight wiring — must
# fold `RENDER_STOPS` into `REASONS['preflight']` and `RENDER_FLAGS` into
# `FLAGS['preflight']` verbatim before this module is called with a
# `Stage` built from reasons.py, or `Ledger` will raise `LedgerError` on
# the first stop.

RENDER_STAGE = "preflight"

RENDER_STOPS: frozenset[str] = frozenset({
    "preflight:hook",              # EXISTS in reasons.py today. Reused verbatim
    "preflight:sequence_missing",  # EXISTS in reasons.py today. Reused verbatim
    "preflight:missing_variable",  # NEW
    "preflight:unrendered_variable",  # NEW
    "preflight:note_too_long",     # NEW
})

RENDER_FLAGS: frozenset[str] = frozenset({
    "preflight:first_name_dropped",  # NEW
    "preflight:copy_unapproved",     # NEW
})


# ------------------------------------------------------------------ lane rules

def lane_of(campaign_name: str) -> str:
    """The lane token out of a `li/<lane>/...` campaign name. A name that
    doesn't match the shape is a bug upstream (a malformed name should
    never have reached this module), so it raises rather than guessing."""
    m = _CAMPAIGN_RE.match(campaign_name)
    if not m:
        raise RenderError(
            f"campaign name does not match 'li/<lane>/...': {campaign_name!r}"
        )
    return m.group(1)


def requires_hook(campaign_name: str) -> bool:
    """Whether this campaign's lane is a hook lane (`HOOK_LANES`: podcast,
    mentorship, and sales since 2026-10-08) whose message 1 carries
    `{{outreach_hook}}` — PRD §7.3 rule 1, and the reason those lanes
    gate BEFORE enrollment, not only before send."""
    return lane_of(campaign_name) in HOOK_LANES


# --------------------------------------------------------------- normalising

def normalize_outbound_text(text: str) -> str:
    """PRD §7.3 rule 5. `\\r\\n` -> `\\n`, then `\\r` -> `\\n`, then
    `.strip()`. Nothing else — NEVER truncates, NEVER collapses an
    interior blank line, because the copy's own `\\n\\n- {{sender_first_name}}`
    sign-off has to survive byte for byte: the engine's verifier compares
    a read-back message against `bodyHash` byte for byte (PRD §5.5, §7.3
    rule 7), and a normaliser that reflows whitespace would make every
    retry of the same order look like a different message."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text.strip()


def _capitalize_first_alpha(text: str) -> str:
    """Upper-cases the first alphabetic character in `text` and leaves
    everything else untouched — including any leading punctuation or
    digits, which stay exactly where they are. A string with no alphabetic
    character at all comes back unchanged."""
    for i, ch in enumerate(text):
        if ch.isalpha():
            return text[:i] + ch.upper() + text[i + 1:]
    return text


def variant_index(person_id: str, variant_count: int) -> int:
    """PRD §7.4, decision D10. A pure function of the person id ALONE —
    never the campaign, never the step — so one person lands on the same
    slot in every step of every campaign, which is exactly what makes a
    re-render after an unknown `POST /orders` outcome reproduce the same
    `stepBodyHashes` and therefore the same `orderKey` (PRD §3.2's three
    orderKey rules). Never salt this with the step id.

    `variant_count < 1` raises `RenderError` — there is no slot to assign
    into. `variant_count == 1` always returns 0."""
    if variant_count < 1:
        raise RenderError(f"variant_count must be >= 1, got {variant_count}")
    digest = hashlib.sha256(person_id.encode("utf-8")).hexdigest()
    return int(digest, 16) % variant_count


def render_text(template: str, values: Mapping[str, str | None]) -> tuple[str, bool]:
    """PRD §7.3 rules 2, 3 and 5, applied in this exact order:

    (i)   If `values.get("first_name")` is blank after stripping, strip a
          LEADING `{{first_name}}, ` clause (position 0 only,
          `_LEAD_NAME_RE`) — NEVER substitutes "there", "friend", "Hi", or
          any other filler. A `{{first_name}}` anywhere OTHER than
          position 0 with no value is not special-cased here — it falls
          through to (ii) and raises there, rather than ever rendering a
          blank.
    (ii)  Substitute every remaining `{{token}}` from `values`; a token
          with no non-blank value raises `RenderError`. By the time
          `render_campaign` calls this, every person who would hit this
          has already been excluded upstream — reaching it from that path
          is a bug, not a data case. A caller that uses this function
          directly gets the same raise, on purpose. When (i) fired, the
          first alphabetic character of what remains AFTER this
          substitution is capitalised — deliberately AFTER, not before:
          the podcast/mentorship lanes' own copy puts `{{outreach_hook}}`
          immediately after the dropped clause, so "the next word" is
          only known once that token has become real text. Capitalising
          before substitution would either land on a character inside the
          still-unresolved `{{outreach_hook}}` token (corrupting it into
          an unknown variable name) or leave a real sentence starting
          lower-case once the hook's own text lands.
    (iii) `normalize_outbound_text`.
    (iv)  THE HARD GATE (rule 3): if a `{{` or `}}` survives anywhere in
          the normalised text, raise, naming the offending substring. This
          runs LAST, after normalisation, on every string including a
          blank one (where it trivially passes) — cheap insurance against
          a variable-name typo in a future copy edit.

    Returns `(rendered_text, dropped_first_name)`.
    """
    text = template
    dropped = False
    needs_cap = False

    first_name_val = (values.get("first_name") or "")
    if not first_name_val.strip():
        m = _LEAD_NAME_RE.match(text)
        if m:
            text = text[m.end():]
            dropped = True
            needs_cap = True

    def _sub(m: re.Match) -> str:
        name = m.group(1)
        val = values.get(name)
        if not (val or "").strip():
            raise RenderError(
                f"unrendered variable {{{{{name}}}}} has no non-blank value"
            )
        return str(val)

    text = _VAR_RE.sub(_sub, text)

    if needs_cap:
        text = _capitalize_first_alpha(text)

    text = normalize_outbound_text(text)

    brace = BRACE_RE.search(text)
    if brace:
        raise RenderError(
            f"brace survived rendering: {brace.group(0)!r} in {text!r}"
        )

    return text, dropped


def check_note_at_load(template: str) -> str | None:
    """PRD §7.3 rule 6, the LOAD half of the two-point length check.
    Returns `'preflight:note_too_long'` when the UNRENDERED template
    exceeds `NOTE_MAX_PLATFORM` (300), else `None`.

    This is deliberately the gross-violation net at copy-load time, NOT
    the binding gate — it measures the template, before any variable is
    filled in. The asymmetry cuts both ways: a 290-character template can
    still render down to 275 once a short name lands and clear pre-flight
    clean, and a 250-character template can still render PAST 280 once a
    long company name lands and get caught only by the pre-flight check
    (`render_campaign`'s own `NOTE_MAX_OURS` gate) that this one cannot
    see coming. That is exactly why both checks exist — this one catches
    a genuinely oversized template before it is ever used; the pre-flight
    check catches what only shows up once real values are in."""
    if len(template) > NOTE_MAX_PLATFORM:
        return "preflight:note_too_long"
    return None


# ------------------------------------------------------------- the campaign

def render_campaign(spec, inp: RenderInput, *, at: str = "preflight") -> RenderResult:
    """PRD §7.3/§7.4, end to end, for one person against one campaign
    spec (a `copy_doc.LinkedInSpec`-shaped object — never imported here by
    name, so this module never depends on `copy_doc` being importable).

    Gate order, first hit wins — this is the ONLY order, because rules 1
    and 4 both say "exclude the person" and the order only decides which
    reason gets reported:

      1. `requires_hook` and a blank `outreach_hook` -> stop
         `preflight:hook`, before enrollment, never only before dispatch.
      2. blank `company_name` -> stop `preflight:missing_variable`.
      3. blank `sender_first_name` -> stop `preflight:missing_variable`.
      4. `spec.approved is not True` -> FLAG `preflight:copy_unapproved`
         (never a stop — the Doc approval is Luka's gate, and this module
         must not silently refuse copy he approved out of band).
      5. Render every message in order; a blank request body (index 0,
         body `""`) short-circuits straight to `text=""`, no gate, no
         length check — PRD §7.1: omitting `message` is not the same as
         sending an empty string.
      6. Step id: index 0 -> `"invite"`, index N -> `f"m{N}"`.
      7. Length: the `invite` step only, non-empty text only —
         `NOTE_MAX_OURS` (280) at `at="preflight"`, `NOTE_MAX_PLATFORM`
         (300) at `at="load"`. Message bodies get no length gate.
      8. A `RenderError` out of `render_text` becomes a stop
         `preflight:unrendered_variable`; it never escapes this function.
      9. Any step that dropped the first-name clause -> FLAG
         `preflight:first_name_dropped`, detail = the step ids,
         comma-joined.

    A stop at any point returns `steps=()` — nothing already built
    survives a later gate failing.
    """
    flags: list[tuple[str, str]] = []

    def _stopped(reason: str, detail: str) -> RenderResult:
        return RenderResult(
            ok=False, person_id=inp.person_id, campaign_name=inp.campaign_name,
            steps=(), stop_reason=reason, stop_detail=detail, flags=tuple(flags),
        )

    if requires_hook(inp.campaign_name) and not (inp.outreach_hook or "").strip():
        return _stopped("preflight:hook", "outreach_hook")

    if not (inp.company_name or "").strip():
        return _stopped("preflight:missing_variable", "company_name")

    if not (inp.sender_first_name or "").strip():
        return _stopped("preflight:missing_variable", "sender_first_name")

    if spec.approved is not True:
        flags.append(("preflight:copy_unapproved", spec.approval_note or "unmarked"))

    values: dict[str, str | None] = {name: getattr(inp, name) for name in LINKEDIN_VARS}

    steps: list[RenderedStep] = []
    dropped_step_ids: list[str] = []

    for msg in spec.messages:
        # `getattr` is deliberate belt-and-braces: U1 adds `bodies` (2-3
        # variants per slot) in this same wave. Until it lands, every
        # message has exactly one body and behaves exactly as before.
        bodies: tuple[str, ...] = tuple(getattr(msg, "bodies", ()) or (msg.body,))

        step_id = "invite" if msg.index == 0 else f"m{msg.index}"

        if msg.index == 0 and bodies[0] == "":
            # A no-note request: omitting `message` is not the same as
            # sending an empty string (PRD §7.1). No render, no gate, no
            # length check — there is nothing here to render or measure.
            steps.append(RenderedStep(
                step_id=step_id, text="", variant_index=0, variant_count=len(bodies),
                dropped_first_name=False,
            ))
            continue

        try:
            idx = variant_index(inp.person_id, len(bodies))
            text, dropped = render_text(bodies[idx], values)
        except RenderError as e:
            return _stopped("preflight:unrendered_variable", str(e))

        if step_id == "invite" and text:
            limit = NOTE_MAX_OURS if at == "preflight" else NOTE_MAX_PLATFORM
            if len(text) > limit:
                return _stopped("preflight:note_too_long", f"{len(text)}>{limit}")

        if dropped:
            dropped_step_ids.append(step_id)

        steps.append(RenderedStep(
            step_id=step_id, text=text, variant_index=idx, variant_count=len(bodies),
            dropped_first_name=dropped,
        ))

    if dropped_step_ids:
        flags.append(("preflight:first_name_dropped", ",".join(dropped_step_ids)))

    return RenderResult(
        ok=True, person_id=inp.person_id, campaign_name=inp.campaign_name,
        steps=tuple(steps), stop_reason=None, stop_detail="", flags=tuple(flags),
    )


def render_batch(spec_by_campaign: Mapping[str, object], inputs: Iterable[RenderInput],
                  *, stage, at: str = "preflight") -> tuple[RenderResult, ...]:
    """Drives `render_campaign` over every input through a ledger `Stage`
    (`Stage(RENDER_STAGE, RENDER_STOPS, RENDER_FLAGS)`, or one built from
    a `reasons.py` that has folded those two vocabularies in — see the
    module comment above). `stage.arrive` then either `pass_on` or `stop`,
    then `stage.flag` for each flag the render produced — the ledger law
    (`arrived == passed + stopped`) holds by construction.

    A campaign name missing from `spec_by_campaign` is a stop
    `preflight:sequence_missing` (an EXISTING code) before `render_campaign`
    is even called — there is no spec to render against.
    """
    results: list[RenderResult] = []
    for inp in inputs:
        stage.arrive(inp)

        spec = spec_by_campaign.get(inp.campaign_name)
        if spec is None:
            stage.stop(inp, "preflight:sequence_missing", inp.campaign_name)
            results.append(RenderResult(
                ok=False, person_id=inp.person_id, campaign_name=inp.campaign_name,
                steps=(), stop_reason="preflight:sequence_missing",
                stop_detail=inp.campaign_name, flags=(),
            ))
            continue

        res = render_campaign(spec, inp, at=at)
        if res.ok:
            stage.pass_on(inp)
        else:
            stage.stop(inp, res.stop_reason, res.stop_detail)
        for code, detail in res.flags:
            stage.flag(inp, code, detail)

        results.append(res)

    return tuple(results)


# --------------------------------------------------------------------- CLI

def _synthetic_leads() -> list[dict]:
    """The four data shapes the CLI's dry run must cover: complete, no
    hook, no first name, no company. In-line, no fixture file — this
    module owns no file under `tools/ingest/fixtures/`."""
    return [
        {
            "id": "synthetic-complete",
            "first_name": "Jamie",
            "company_name": "Acme Property Group",
            "sender_first_name": "Luka",
            "outreach_hook": "you mentioned pet-friendly buildings on the ProfitCoach podcast",
        },
        {
            "id": "synthetic-no-hook",
            "first_name": "Jamie",
            "company_name": "Acme Property Group",
            "sender_first_name": "Luka",
            "outreach_hook": "",
        },
        {
            "id": "synthetic-no-first-name",
            "first_name": "",
            "company_name": "Acme Property Group",
            "sender_first_name": "Luka",
            "outreach_hook": "you mentioned pet-friendly buildings on the ProfitCoach podcast",
        },
        {
            "id": "synthetic-no-company",
            "first_name": "Jamie",
            "company_name": "",
            "sender_first_name": "Luka",
            "outreach_hook": "you mentioned pet-friendly buildings on the ProfitCoach podcast",
        },
    ]


def main(argv: list[str] | None = None) -> int:
    """Parses the real LinkedIn copy doc, renders every campaign against
    the four synthetic leads above, drives a `ledger.Ledger`/
    `Stage(RENDER_STAGE, RENDER_STOPS, RENDER_FLAGS)` through
    `render_batch`, and persists the run via `report.write_report`.
    Printing is not persisting — the report file is the durable record.

    Returns 1 when the ledger does not balance, 0 otherwise. Never passes
    `--apply` (there is no such flag here — this module never writes
    outside the report directory)."""
    from . import copy_doc  # the one place outside a test this is imported

    ap = argparse.ArgumentParser(prog="render_linkedin")
    ap.add_argument("--doc", default=copy_doc.LINKEDIN_COPY_DOC)
    ap.add_argument("--report-dir", default=None,
                     help="default: tools/ingest/runs")
    ap.add_argument("--label", default="wpu8-render")
    args = ap.parse_args(argv)

    specs = copy_doc.parse_linkedin(args.doc)

    inputs = [
        RenderInput(
            person_id=f"{lead['id']}:{campaign_name}",
            campaign_name=campaign_name,
            first_name=lead["first_name"],
            company_name=lead["company_name"],
            sender_first_name=lead["sender_first_name"],
            outreach_hook=lead["outreach_hook"],
        )
        for lead in _synthetic_leads()
        for campaign_name in specs
    ]

    started = now_iso()
    led = Ledger("ingest", vocabulary={RENDER_STAGE: RENDER_STOPS},
                 flag_vocabulary={RENDER_STAGE: RENDER_FLAGS})
    stage = led.stage(RENDER_STAGE, input=args.doc)
    results = render_batch(specs, inputs, stage=stage, at="preflight")
    ended = now_iso()

    print(led.render())
    print(f"{len(results)} renders, {sum(1 for r in results if r.ok)} ok, "
          f"{sum(1 for r in results if not r.ok)} stopped")

    path, _report = write_report(
        tool="ingest", label=args.label, ledger=led, started=started, ended=ended,
        extra={"campaigns": sorted(specs), "leads": [l["id"] for l in _synthetic_leads()]},
        directory=args.report_dir,
    )
    if path:
        print(f"report: {path}")

    return 0 if led.balanced() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
