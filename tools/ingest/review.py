"""
R4/R7: the personalized email Luka approves, and the variables it is sent with.

    python3 -m tools.ingest.review render ROUTING.json             # dry run
    python3 -m tools.ingest.review render ROUTING.json --apply     # writes Attio
    python3 -m tools.ingest.review render ROUTING.json --label L
    python3 -m tools.ingest.review render ROUTING.json --vars RUN-email1-verified.json --apply

`context/process/16-research-driven-allocation.md` R4/R7, as Luka confirmed
them (decisions.md 2026-10-05, "Send-time variables live on the person as
one `send_vars` field": "Yes, build it"). Two person fields, ever:
`send_vars` (every per-pick variable as one JSON object, plus `_campaign`
and `_expires_at`) and `review_email` (subject + step-1 body, filled, for
the "To approve" view). `hook_status` is the one approval switch.

For every person in the routing file's `person_campaign`:

- **Research-personalized** (the copy uses a per-pick variable,
  `dispatch.uses_pick_vars`): `send_vars` is built from the routing file's
  `person_vars` / `person_vars_expire` and the campaign's name, the email is
  rendered with exactly those values, and Attio gets `send_vars`,
  `review_email` and `hook_status = draft` whenever the text differs from
  the stored `review_email`. Same text: the status stands and only fresher
  `send_vars` are written. **An approval stands while dispatch would still
  push it** (`push_hold` is None: same campaign, unexpired, approved, and
  the stored text is the render of the stored `send_vars`): a newer
  research run (one more day on the market) then changes nothing, and the
  approved email goes out on the next dispatch. Without this a with-days
  listing re-renders every run and can never be sent.
- **Hook-only** (the copy uses {{outreach_hook}} and no per-pick variable):
  today's rule. `review_email` is written for Luka to read; `hook_status`
  is never touched, so a render never resets a hook approval — except a
  FIRST render of an older decided status with no stored `review_email`
  (2026-10-06): a verdict given before Luka ever saw an email does not
  cover this one, so it resets to draft and is always written, cap or not
  (there is no per-lead/researched-style text-match gate behind a hook-only
  pick, only pre-flight's bare `gate:hook_not_approved`).
- **Per-lead** (sales hook x magnet, 2026-10-26; the copy carries
  {{subject_1}}/{{email_1}}/{{email_2}}/{{email_3}},
  `sales_send.uses_per_lead_copy`): the person's verified email 1 comes
  from the `--vars` file(s) (`email1 verify-ingest`), first name filled,
  emails 2-3 filled from the magnet's templates with the short company
  name. Attio gets `send_vars` (hidden ids, `_batch`, the 4 texts),
  `review_email` (Campaign / Pair / Verifier headers, Subject, body) and
  `hook_status = draft`. An approval from this batch is kept; a draft
  Luka edited in this batch is kept byte for byte (`luka_edit_kept`).
  Checked BEFORE the research branch below, or a per-lead pick would stop
  `review:not_personalized`.
- Anything else stops `review:not_personalized`; a LinkedIn pick
  `review:not_email`.

The variables are the ones the push sends (`dispatch.lead_payload` with
`send_vars`, resolved by `dispatch.resolve_required`). The copy is the
campaign's own, read from the sending provider (`provider.campaign`), the
same read pre-flight judges. Dispatch's gate is `push_hold`, which renders
the same way from the judged campaign's `steps`. The send never uses the
review text.

A batch's new drafts are capped at `MAX_DRAFTS` (`--max-drafts`, Luka
2026-10-28: "moving forward maximum of 10 drafts. no need for more"), counted
across every applied render of the same batch, not just this run (a re-run
after a missing or partial report drafts no more on top of what an earlier
run already wrote): over the cap, the first `MAX_DRAFTS` go out round-robin
by level then by campaign/pair, the plan's own order breaking ties; the rest
stop `review:over_cap`, never written (no `hook_status`). Approvals,
rejections and Luka's own edits are never drafts and are never held by the
cap — nor is the hook-only first-render safety demotion (below): it is a
one-way-door guard, not a new draft to ration, and holding it would leave an
`approved` status standing with no `review_email` ever shown.

One ledger stage, `review` (`reasons.REVIEW_REASONS`). Every run writes
`tools/ingest/runs/<date>-<label>.json`, renders included (each with its
`outcome`), in a `finally` block: a render that crashes after some Attio
writes still leaves its report, `partial: true`, and every reader refuses
that batch (F23.11). Dry by default. With `--vars` the default label is
`<batch>-review`, the label `report.newest('review', batch)` finds.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone

from . import dispatch, preflight, sales_send
from . import provider as sending_provider
from . import report as report_mod
from .attio import Attio, AttioError
from .ledger import Ledger, LedgerError
from .reasons import REVIEW_FLAGS, REVIEW_REASONS
from .reply_text import short_company_name
from .report import now_iso, write_report

PEOPLE = "people"

# `{{name}}` with nothing else inside, the only shape a lead variable takes.
# Spintax and platform tokens (`{{RANDOM | a | b}}`) never match and are left
# exactly as written.
_TOKEN = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")


def _norm(text: str | None) -> str:
    """Line endings and trailing spaces never count as a change, so an
    approval survives Attio storing the text a little differently."""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    return "\n".join(line.rstrip() for line in lines).strip()


def step_one(campaign) -> list[tuple[str, str]]:
    """[(subject, body)] for every enabled variant of the campaign's first
    step (a provider `Campaign`). Several variants are an A/B test; the
    person may get any one."""
    steps = preflight.steps(campaign)
    if not steps:
        return []
    return [(v.subject or "", v.body or "") for v in steps[0].variants if not v.disabled]


def step_one_judged(steps: list[dict] | None) -> list[tuple[str, str]]:
    """`step_one` over a judged campaign's `steps` (`preflight.judge_campaign`
    copies them verbatim from the same provider read), for dispatch."""
    if not steps:
        return []
    return [(v.get("subject") or "", v.get("body") or "")
            for v in steps[0].get("variants") or [] if not v.get("disabled")]


def fill(text: str, payload: dict) -> tuple[str, list[str]]:
    """`text` with every variable the payload fills replaced by its value,
    plus the lead variables it could not fill. Those stay visible as
    `{{name}}` so Luka sees the hole (dispatch holds such a pick
    `push:missing_variable` anyway)."""
    unfilled: list[str] = []

    def sub(m: re.Match) -> str:
        name = m.group(1)
        value = dispatch.resolve_required(payload, name)
        if value:
            return value
        if name not in preflight.NON_LEAD_COPY_TOKENS and name not in unfilled:
            unfilled.append(name)
        return m.group(0)

    return _TOKEN.sub(sub, text), unfilled


def render_email(campaign_name: str, variants: list[tuple[str, str]],
                 payload: dict) -> tuple[str, list[str]]:
    """The review text: the campaign's name, then each enabled step-1
    variant's subject and body, filled. Returns (text, unfilled names)."""
    blocks = [f"Campaign: {campaign_name}"]
    unfilled: list[str] = []
    for i, (subject, body) in enumerate(variants):
        s, missing_s = fill(subject, payload)
        b, missing_b = fill(body, payload)
        head = f"Variant {chr(ord('A') + i)}\n" if len(variants) > 1 else ""
        blocks.append(f"{head}Subject: {s}\n\n{b}")
        unfilled += [n for n in missing_s + missing_b if n not in unfilled]
    return _norm("\n\n".join(blocks)), unfilled


def push_hold(person: dict, send_vars: dict, campaign_name: str,
              variants: list[tuple[str, str]], payload: dict,
              now: datetime) -> tuple[str, str] | None:
    """R7's gate for a research-personalized pick, shared by dispatch (at
    push) and the render (does an approval still stand). None when the
    email may go; else (push code, why). In order: no `send_vars` for this
    campaign (`dispatch.send_vars_for`) is pending; rejected is rejected;
    not approved is `push:fact_expired` once its facts expired, else
    pending; approved goes when the email rendered from `payload` (built
    with those `send_vars`) equals the stored `review_email`: approved
    means approved for this exact text. An approved email never expires
    (DS-6, Luka 2026-10-25: "Approved emails dispatch as they are even if a
    week late... the 48h listing-fact expiry must not hold an email Luka
    has approved")."""
    if not send_vars:
        return "push:review_pending", f"no send_vars written for {campaign_name}"
    status = Attio.value(person, dispatch.HOOK_STATUS)
    if status == dispatch.REJECTED:
        return "push:review_rejected", "hook_status is 'rejected'"
    if status != dispatch.APPROVED:
        expires = send_vars.get(dispatch.SV_EXPIRES)
        if expires is not None and dispatch.fact_expired(expires, now):
            return "push:fact_expired", f"send_vars expired at {expires}"
        return "push:review_pending", f"hook_status is {status!r}"
    text, _ = render_email(campaign_name, variants, payload)
    if text != _norm(Attio.value(person, dispatch.REVIEW_EMAIL)):
        return "push:review_pending", "the approved review_email is not this render"
    return None


def _dump(send_vars: dict) -> str:
    return json.dumps(send_vars, sort_keys=True, ensure_ascii=False)


def fill_values(person: dict, company: dict | None, row_values: dict | None = None) -> dict:
    """The one `values` dict all four per-lead texts are filled from
    (F13): the verified row's `values` (listing_name), the greeting first
    name (`dispatch._names`: "C David Barton" is David) and the SHORT
    company name (`reply_text.short_company_name`; the full Attio name,
    `company_name`, is never a fill source). `set-magnet` refills emails
    2-3 through the same dict."""
    company_full = Attio.value(company, "name") if company else None
    return {**dict(row_values or {}), "first_name": dispatch._names(person)[0],
            "company": short_company_name(company_full)}


def luka_edited(review_email, send_vars: dict) -> bool:
    """Luka edited the draft Attio holds: its parsed subject or body
    differs from send_vars `subject_1` / `email_1` after `_norm` (the
    header lines are never compared; a changed verifier note is never an
    edit). A review_email he broke (no Subject line) counts as edited: it
    is kept, and dispatch holds it push:per_lead_invalid. Nothing stored,
    nothing edited."""
    if not str(review_email or "").strip() or not send_vars:
        return False
    parsed = sales_send.parse_review_email(review_email)
    if parsed is None:
        return True
    return (_norm(parsed[0]) != _norm(send_vars.get("subject_1"))
            or _norm(parsed[1]) != _norm(send_vars.get("email_1")))


# ---------------------------------------------------------------- draft cap (WAVE 4a)
# Luka 2026-10-28: "moving forward maximum of 10 drafts. no need for more."
# A run's NEW drafts — every pick about to get `hook_status: draft` written,
# per-lead or researched alike — are capped. Approvals, rejections and
# Luka's own edits are never drafts: they are written in the main loop
# immediately, before the cap is ever consulted, so the cap can never drop
# one of those (they are counted first, by construction).
MAX_DRAFTS = 10

LEVEL_ORDER = ("L4", "L3", "L2", "L1")


def _draft_level(campaign_name: str | None) -> str:
    """The level token inside a `/`-separated campaign name, wherever it
    sits (`sales/Leasing/L4/...`, `podcast/L4/...`); `''` when the name
    carries none. Same search-every-token shape as `dispatch._lane_of`, for
    the same reason: campaign-name grammars differ by lane."""
    for part in str(campaign_name or "").split("/"):
        token = part.strip()
        if token in LEVEL_ORDER:
            return token
    return ""


def _draft_group(cid: str, sv: dict | None) -> str:
    """The cap's round-robin bucket within a level: a per-lead pick's hook
    x magnet pair when `sv` carries one, else the campaign id."""
    hook = (sv or {}).get(sales_send.SV_HOOK)
    magnet = (sv or {}).get(sales_send.SV_MAGNET)
    if hook or magnet:
        return f"{hook or ''}x{magnet or ''}"
    return cid


def _fair_admit_order(keys: list[tuple[str, str]]) -> list[int]:
    """`keys[i] = (level, group)` for a batch of pending drafts, in the
    plan's own order. Returns every index once, in the order the cap admits
    them: round-robin across levels (L4,L3,L2,L1 first, whichever are
    present, then any other level in first-seen order), and within one
    level round-robin across its groups (first-seen order); within one
    group, the plan's own order survives untouched. Pure and side-effect
    free: `render` only ever takes `[:max_drafts]` of what this returns."""
    levels: list[str] = []
    by_level: dict[str, list[int]] = {}
    for i, (level, _group) in enumerate(keys):
        if level not in by_level:
            by_level[level] = []
            levels.append(level)
        by_level[level].append(i)
    ordered_levels = ([l for l in LEVEL_ORDER if l in by_level]
                     + [l for l in levels if l not in LEVEL_ORDER])

    def _round_robin(indices: list[int]) -> list[int]:
        order: list[str] = []
        queues: dict[str, list[int]] = {}
        for i in indices:
            g = keys[i][1]
            if g not in queues:
                queues[g] = []
                order.append(g)
            queues[g].append(i)
        out: list[int] = []
        while any(queues[g] for g in order):
            for g in order:
                if queues[g]:
                    out.append(queues[g].pop(0))
        return out

    lanes = [_round_robin(by_level[l]) for l in ordered_levels]
    out: list[int] = []
    while any(lanes):
        for lane in lanes:
            if lane:
                out.append(lane.pop(0))
    return out


def _batch_drafted_ids(batch: str | None) -> set[str]:
    """Record ids already given a NEW `hook_status: draft` (outcome
    `rendered` or `reset_to_draft`) by an earlier APPLIED review run of
    this same batch. MEDIUM (verifier, 2026-10-28): decisions.md
    2026-10-28's "at most 10 drafts per round" is the whole batch, not one
    `render` invocation — dispatch.sh and approve_drafts tell the operator
    to re-run `review render --apply` on a missing or partial report, so a
    second run over the same batch is a normal path and must not draft
    `MAX_DRAFTS` more on top of what an earlier run already wrote. Reads
    every applied `<batch>-review` report on disk (`report.all`); a dry
    run never counts here since it writes no such report, exactly as it
    writes nothing to Attio."""
    if not batch:
        return set()
    ids: set[str] = set()
    for path in report_mod.all("review", batch):
        try:
            renders = report_mod.load(path)["report"]["review"]["renders"]
        except (KeyError, TypeError, OSError, ValueError):
            continue
        for r in renders:
            if isinstance(r, dict) and r.get("outcome") in ("rendered", "reset_to_draft"):
                rid = r.get("record_id")
                if rid:
                    ids.add(rid)
    return ids


def load_email_vars(paths) -> tuple[dict, str | None]:
    """({record_id: verified row}, batch) from the `--vars` file(s)
    (`tools/research/runs/<run>-email1-verified.json`). The batch is the
    files' top-level `batch` (set by `email1 prepare --batch`); files that
    name different batches raise ValueError."""
    rows: dict = {}
    batches: set[str] = set()
    for path in paths or ():
        with open(path) as f:
            doc = json.load(f)
        batches.add(str(doc.get("batch") or ""))
        for rid, row in (doc.get("people") or {}).items():
            rows[rid] = row
    if len(batches) > 1:
        raise ValueError(f"the --vars files name different batches: {sorted(batches)}")
    batch = next(iter(batches), "") or None
    return rows, batch


def render(routing: dict, attio, provider, ledger, *, now: datetime | None = None,
           email_vars: dict | None = None, batch: str | None = None,
           renders: list | None = None, max_drafts: int = MAX_DRAFTS) -> dict:
    """Stage `review`: one row per person in `routing["person_campaign"]`,
    in that map's order. A pass is a person whose render Attio holds after
    this run (or would, dry). Every other row stops with a code from
    `REVIEW_REASONS`. Two reads of Attio (the people, their companies) and
    one campaign read per distinct campaign id; one write per person whose
    fields must change, a no-op in a dry run. `now` judges expiry (default:
    the clock). `email_vars` ({record_id: verified row}) and `batch` feed
    the per-lead branch; `renders`, when given, is filled as the run goes
    (the caller's report keeps what was written before a crash).

    `max_drafts` (WAVE 4a, Luka 2026-10-28): a batch's new drafts — every
    pick about to get `hook_status: draft` written — are capped at this
    many ACROSS the whole batch (`_batch_drafted_ids` reads every earlier
    applied review report for this `batch` and shrinks this run's budget
    by what it already drafted — a re-run over the same batch, the normal
    path after a missing or partial report, never drafts more on top); 0
    means no cap. Approvals, rejections and Luka's own edits are written
    immediately, never held by the cap, and neither is the hook-only
    first-render safety demotion (`bypass_cap` above — a one-way-door
    guard, not a new draft). Over the cap, the first (budget) write in a
    stable, fair order (round-robin across levels L4,L3,L2,L1, then across
    campaigns/pairs, then the plan's own order — `_fair_admit_order`); the
    rest stop `review:over_cap`, untouched in Attio (no `hook_status`
    written)."""
    now = now or datetime.now(timezone.utc)
    stage = ledger.stage("review")
    picks = dispatch.routing_person_campaigns(routing)
    person_vars = dispatch.routing_person_vars(routing)
    person_expire = dispatch.routing_person_vars_expire(routing)
    channels = dispatch.routing_channels(routing)
    person_channels = dispatch.routing_person_channels(routing)
    stage.arrive(list(picks))

    by_reason: dict[str, int] = {}
    renders = renders if renders is not None else []
    counts = {"written": 0, "rendered": 0, "unchanged": 0, "approval_kept": 0,
              "reset_to_draft": 0, "luka_edit_kept": 0}
    pending: list[dict] = []   # draft candidates the cap hasn't ruled on yet

    def stop(rid: str, code: str, detail: str) -> None:
        stage.stop(rid, code, detail=detail)
        by_reason[code] = by_reason.get(code, 0) + 1

    email_picks: dict[str, str] = {}
    for rid, cid in picks.items():
        if "LinkedIn" in (person_channels.get(rid), channels.get(cid)):
            stop(rid, "review:not_email", cid)
        else:
            email_picks[rid] = cid

    people: dict = {}
    companies: dict = {}
    read_error = None
    if email_picks:
        try:
            people = attio.by_ids(PEOPLE, list(email_picks))
            company_ids = set()
            for p in people.values():
                ref = (p.get("values") or {}).get("company") or []
                if ref:
                    company_ids.add(ref[0].get("target_record_id"))
            companies = attio.by_ids("companies", company_ids)
        except Exception as e:      # noqa: BLE001 — every row then stops with the reason
            read_error = f"attio read failed: {e}"[:160]

    copy_cache: dict[str, tuple] = {}

    def campaign_copy(cid: str) -> tuple:
        """(campaign, step-1 variants, why there is no copy) per campaign id."""
        if cid not in copy_cache:
            try:
                campaign = preflight._as_campaign(provider.campaign(cid))
            except Exception as e:      # noqa: BLE001 — a placeholder id can raise
                copy_cache[cid] = (None, [], f"{cid}: campaign read failed: {e}"[:160])
            else:
                variants = step_one(campaign) if campaign is not None else []
                why = (f"{cid}: no such campaign at the provider" if campaign is None
                       else f"{cid}: no enabled step-1 copy" if not variants else "")
                copy_cache[cid] = (campaign, variants, why)
        return copy_cache[cid]

    decided = (dispatch.APPROVED, dispatch.REJECTED)
    for rid, cid in email_picks.items():
        if read_error is not None:
            stop(rid, "review:failed", read_error)
            continue
        person = people.get(rid)
        if person is None:
            stop(rid, "review:no_person", rid)
            continue
        if not dispatch._email(person):
            # Only Email picks reach here (LinkedIn stopped review:not_email
            # above): no address means no email to approve (2026-10-12).
            stop(rid, "review:no_email", rid)
            continue
        if Attio.value(person, "do_not_contact") is True:
            # Never put a do-not-contact person in front of Luka (2026-10-06:
            # a founder found deceased after the plan was frozen).
            stop(rid, "review:do_not_contact", rid)
            continue
        campaign, variants, why = campaign_copy(cid)
        if why:
            stop(rid, "review:no_campaign_copy", why)
            continue
        copy_vars = preflight.copy_required_vars(campaign)
        if sales_send.uses_per_lead_copy(copy_vars):
            ref = (person.get("values") or {}).get("company") or []
            company = companies.get(ref[0].get("target_record_id")) if ref else None
            row = per_lead_render(rid, cid, person, company, campaign, variants,
                                  (email_vars or {}).get(rid), batch, stop)
            if row is None:
                continue
            outcome, writes, flag = row["outcome"], row.pop("writes"), row.pop("flag")
            if dispatch.HOOK_STATUS in writes:
                # A new draft: held for the cap, never written here.
                pending.append({"rid": rid, "writes": writes, "outcome": outcome,
                                "flag": flag, "row": row,
                                "level": _draft_level(row["campaign_name"]),
                                "group": _draft_group(cid, row.get("send_vars"))})
                continue
            if writes:
                try:
                    attio.merge(PEOPLE, rid, writes)
                except Exception as e:      # noqa: BLE001
                    stop(rid, "review:failed", f"{rid}: {e}"[:160])
                    continue
                counts["written"] += 1
            counts[outcome] += 1
            if flag:
                stage.flag(rid, *flag)
            stage.pass_on(rid)
            renders.append(row)
            continue
        researched = dispatch.uses_pick_vars(copy_vars)
        if not researched and "outreach_hook" not in copy_vars:
            stop(rid, "review:not_personalized", cid)
            continue

        ref = (person.get("values") or {}).get("company") or []
        company = companies.get(ref[0].get("target_record_id")) if ref else None
        name = campaign.name or cid
        status_before = Attio.value(person, dispatch.HOOK_STATUS)
        stored_text = _norm(Attio.value(person, dispatch.REVIEW_EMAIL))
        status_after, sv, outcome, flag = status_before, None, "rendered", None
        # HIGH (verifier, 2026-10-28): set True only for the hook-only
        # first-render safety demotion below. That write is the 2026-10-06
        # guard ("a verdict given before Luka ever saw an email does not
        # cover this one") undoing a stale `hook_status: approved` — the
        # ONLY gate a hook-only pick gets at dispatch is pre-flight's
        # `gate:hook_not_approved` (a bare status check, no text match like
        # `push_hold` or per-lead's `push:per_lead_stale`/`rendered_ids`).
        # Holding this write over the cap would leave the person approved
        # with no `review_email` ever shown, and dispatch would then send
        # an email Luka never saw. It must always be written, cap or not.
        bypass_cap = False

        if researched:
            sv = {**person_vars.get(rid, {}), dispatch.SV_CAMPAIGN: name}
            if rid in person_expire:
                sv[dispatch.SV_EXPIRES] = person_expire[rid]
            text, unfilled = render_email(name, variants,
                                          dispatch.lead_payload(person, company, send_vars=sv))
            stored_sv = dispatch.send_vars_for(person, name)
            if text == stored_text and status_before in (dispatch.DRAFT, *decided):
                # Same email: the verdict on it stands; fresher facts that
                # render identically are written without touching it.
                writes = {dispatch.SEND_VARS: _dump(sv)} if stored_sv != sv else {}
                outcome = "unchanged"
                flag = ("review:unchanged", f"{rid} kept {status_before}")
            elif push_hold(person, stored_sv, name, variants,
                           dispatch.lead_payload(person, company, send_vars=stored_sv),
                           now) is None:
                # Luka approved the email Attio holds and dispatch would
                # still send it: keep it. An approval never expires (DS-6).
                writes, sv, text, unfilled = {}, stored_sv, stored_text, []
                outcome = "approval_kept"
                flag = ("review:approval_kept", f"{rid} approved text kept")
            else:
                writes = {dispatch.SEND_VARS: _dump(sv), dispatch.REVIEW_EMAIL: text,
                          dispatch.HOOK_STATUS: dispatch.DRAFT}
                status_after = dispatch.DRAFT
                if status_before in decided:
                    outcome = "reset_to_draft"
                    flag = ("review:reset_to_draft", f"{rid} was {status_before}, render changed")
        else:
            # Hook-only: today's rule. The text is for Luka's eyes;
            # `hook_status` belongs to the hook flow and is never written.
            text, unfilled = render_email(name, variants, dispatch.lead_payload(person, company))
            writes = {} if text == stored_text else {dispatch.REVIEW_EMAIL: text}
            if not writes:
                outcome = "unchanged"
                flag = ("review:unchanged", f"{rid} kept {status_before}")
            elif not stored_text and status_before in decided:
                # First render for this person: a verdict given before Luka
                # ever saw an email (e.g. a September hook approved for
                # another lane) does not cover this one (2026-10-06). Never
                # held by the cap (see `bypass_cap` above).
                writes[dispatch.HOOK_STATUS] = dispatch.DRAFT
                status_after = dispatch.DRAFT
                outcome = "reset_to_draft"
                flag = ("review:reset_to_draft", f"{rid} was {status_before}, first render")
                bypass_cap = True

        if unfilled and outcome != "approval_kept":
            # A pick missing a variable (no listing researched yet, no opener
            # stamped yet) is held, never put in front of Luka half-filled;
            # dispatch would hold it push:missing_variable anyway (2026-10-06).
            stop(rid, "review:missing_variable", f"{rid} {', '.join(unfilled)}")
            continue
        row = {"record_id": rid, "campaign_id": cid, "campaign_name": name,
              "status_before": status_before, "status_after": status_after,
              "send_vars": sv, "unfilled": unfilled, "text": text, "outcome": outcome}
        if dispatch.HOOK_STATUS in writes and not bypass_cap:
            # A new draft: held for the cap, never written here.
            pending.append({"rid": rid, "writes": writes, "outcome": outcome, "flag": flag,
                            "row": row, "level": _draft_level(name),
                            "group": _draft_group(cid, sv)})
            continue
        if writes:
            try:
                attio.merge(PEOPLE, rid, writes)
            except Exception as e:      # noqa: BLE001
                stop(rid, "review:failed", f"{rid}: {e}"[:160])
                continue
            counts["written"] += 1
        counts[outcome] += 1
        if flag:
            stage.flag(rid, *flag)
        if unfilled:
            stage.flag(rid, "review:unfilled_variable", f"{rid} {', '.join(unfilled)}")
        stage.pass_on(rid)
        renders.append(row)

    # The draft cap (WAVE 4a): decide, over every pick that would get a NEW
    # `hook_status: draft` written this run, which go out — round-robin by
    # level then by campaign/pair, the plan's own order as the tiebreak
    # within one group (`_fair_admit_order`) — then write exactly those and
    # stop the rest `review:over_cap`, untouched. The budget is
    # `max_drafts` MINUS whatever this batch has already drafted in an
    # earlier applied run (`_batch_drafted_ids`, MEDIUM): the cap is per
    # batch, not per invocation.
    admitted = set(range(len(pending)))
    held = 0
    if max_drafts:
        budget = max(0, max_drafts - len(_batch_drafted_ids(batch)))
        if len(pending) > budget:
            keys = [(p["level"], p["group"]) for p in pending]
            admitted = set(_fair_admit_order(keys)[:budget])
            held = len(pending) - len(admitted)
    drafts_ok = 0
    for i, p in enumerate(pending):
        rid, writes = p["rid"], p["writes"]
        if i not in admitted:
            stop(rid, "review:over_cap", f"{rid}: over the {max_drafts}-draft cap this run")
            continue
        try:
            attio.merge(PEOPLE, rid, writes)
        except Exception as e:      # noqa: BLE001
            stop(rid, "review:failed", f"{rid}: {e}"[:160])
            continue
        counts["written"] += 1
        counts[p["outcome"]] += 1
        if p["flag"]:
            stage.flag(rid, *p["flag"])
        if p["row"].get("unfilled"):
            stage.flag(rid, "review:unfilled_variable", f"{rid} {', '.join(p['row']['unfilled'])}")
        stage.pass_on(rid)
        renders.append(p["row"])
        drafts_ok += 1

    done_key = "would_write" if attio.dry_run else "written"
    return {"picks": len(picks), "rendered": len(renders), done_key: counts["written"],
            "unchanged": counts["unchanged"], "approval_kept": counts["approval_kept"],
            "reset_to_draft": counts["reset_to_draft"],
            "luka_edit_kept": counts["luka_edit_kept"], "batch": batch,
            "by_reason": by_reason, "renders": renders,
            "max_drafts": max_drafts, "drafts_written": drafts_ok, "drafts_held": held}


def per_lead_render(rid: str, cid: str, person: dict, company: dict | None, campaign,
                    variants: list, row: dict | None, batch: str | None, stop) -> dict | None:
    """RV-1, one per-lead pick: the render row (plus `writes` and `flag`,
    popped by the caller), or None after `stop(...)`. Never calls
    `dispatch.lead_payload` for these texts and never writes
    `_expires_at`. The decision, first match wins:

      approved, stored `_hook_id`, stored `_batch` == batch   approval_kept
      stored `_batch` == batch and Luka edited the draft      luka_edit_kept
      stored == new send_vars and (same text, or rejected)    unchanged
      otherwise: write send_vars, review_email, draft         rendered
                 (reset_to_draft when it was approved or rejected)
    """
    if len(variants) != 1:
        stop(rid, "review:no_campaign_copy",
             f"{cid}: {len(variants)} enabled step-1 variants; a per-lead campaign has one")
        return None
    if not row:
        stop(rid, "review:no_email1", f"{rid}: no verified email 1 for this person")
        return None
    name = campaign.name or cid
    if str(row.get("campaign_id") or "") != str(cid) or (row.get("campaign_name") or "") != (campaign.name or ""):
        stop(rid, "review:campaign_mismatch",
             f"{rid}: verified for {row.get('campaign_id')} {row.get('campaign_name')!r}, "
             f"routed to {cid} {campaign.name!r}")
        return None
    sv, unfilled = sales_send.build_send_vars(
        campaign_name=name, hook_id=row.get("hook_id"), magnet_id=row.get("magnet_id"),
        config_version=row.get("config_version"), batch=batch,
        subject_1=row.get("subject_1"), email_1=row.get("email_1"),
        email_2_template=row.get("email_2_template"), email_3_template=row.get("email_3_template"),
        values=fill_values(person, company, row.get("values")))
    if unfilled:
        stop(rid, "review:missing_variable", f"{rid} {', '.join(unfilled)}")
        return None
    text = sales_send.format_review_email(name, row.get("pair_label"), row.get("verifier_note"),
                                          sv["subject_1"], sv["email_1"])
    status_before = Attio.value(person, dispatch.HOOK_STATUS)
    stored_sv = dispatch.send_vars_for(person, name)
    stored_raw = Attio.value(person, dispatch.REVIEW_EMAIL)
    same_batch = bool(batch) and bool(stored_sv) and \
        str(stored_sv.get(sales_send.SV_BATCH) or "") == str(batch)
    writes: dict = {}
    flag = None
    status_after = status_before
    if status_before == dispatch.APPROVED and stored_sv.get(sales_send.SV_HOOK) and same_batch:
        outcome, sv, text = "approval_kept", stored_sv, _norm(stored_raw)
        flag = ("review:approval_kept", f"{rid} approved in {batch}: kept, nothing written")
    elif same_batch and luka_edited(stored_raw, stored_sv):
        outcome, sv, text = "luka_edit_kept", stored_sv, str(stored_raw)
        flag = ("review:luka_edit_kept", f"{rid} edited by Luka in {batch}: kept as he wrote it")
    elif stored_sv == sv and (_norm(stored_raw) == _norm(text) or status_before == dispatch.REJECTED):
        outcome = "unchanged"
        flag = ("review:unchanged", f"{rid} kept {status_before}")
    else:
        writes = {dispatch.SEND_VARS: _dump(sv), dispatch.REVIEW_EMAIL: text,
                  dispatch.HOOK_STATUS: dispatch.DRAFT}
        status_after = dispatch.DRAFT
        outcome = "rendered"
        if status_before in (dispatch.APPROVED, dispatch.REJECTED):
            outcome = "reset_to_draft"
            flag = ("review:reset_to_draft", f"{rid} was {status_before}, render changed")
    return {"record_id": rid, "campaign_id": cid, "campaign_name": name,
            "status_before": status_before, "status_after": status_after,
            "send_vars": sv, "unfilled": [], "text": text, "outcome": outcome,
            "hook_id": sv.get(sales_send.SV_HOOK), "magnet_id": sv.get(sales_send.SV_MAGNET),
            "writes": writes, "flag": flag}


def run(routing: dict, attio, provider, *, label: str, apply: bool,
        email_vars: dict | None = None, batch: str | None = None,
        max_drafts: int = MAX_DRAFTS) -> dict:
    """Render, print a summary, persist the run report. Returns the report
    (`run_report` holds its path); the caller exits 1 when it is not
    balanced. The report is written in a `finally` block: a render that
    raises after some Attio writes still leaves an applied report, marked
    `partial: true`, holding the renders written so far (F13, F23.11); the
    error is then raised on."""
    started = now_iso()
    led = Ledger("ingest", REVIEW_REASONS, REVIEW_FLAGS)
    ledger_errors: list[str] = []
    result = None
    renders: list[dict] = []
    path = report = None
    try:
        result = render(routing, attio, provider, led, email_vars=email_vars, batch=batch,
                        renders=renders, max_drafts=max_drafts)
    except LedgerError as e:
        ledger_errors.append(str(e))
    finally:
        partial = result is None
        review_out = result if result is not None else {"batch": batch, "renders": renders}
        path, report = write_report(tool="ingest", label=label, ledger=led, started=started,
                                    ended=now_iso(), applied=apply, ledger_errors=ledger_errors,
                                    extra={"review": review_out}, partial=partial)
        report["run_report"] = path
        if partial:
            print(f"PARTIAL review render: {len(renders)} rendered before it stopped; "
                  f"report {path} (partial: true)", file=sys.stderr)

    if result is not None:
        done = result.get("written", result.get("would_write", 0))
        verb = "written" if apply else "would write"
        print(f"REVIEW   {result['picks']} picks, {result['rendered']} personalized "
              f"rendered, {done} {verb}; {result['unchanged']} unchanged (status kept), "
              f"{result['approval_kept']} approval kept, "
              f"{result['reset_to_draft']} reset to draft, "
              f"{result['luka_edit_kept']} Luka edit kept")
        if result.get("max_drafts"):
            # LOW (verifier, 2026-10-28): the same written/would-write verb
            # as the REVIEW line above, so a dry run never claims it wrote.
            print(f"cap {result['max_drafts']}: {result['drafts_written']} {verb}, "
                  f"{result['drafts_held']} held review:over_cap")
        for code, n in sorted(result["by_reason"].items(), key=lambda kv: -kv[1]):
            print(f"         {n:6}  {code}")
    if not apply:
        print(f"\nDRY RUN — {attio.writes_skipped} Attio writes suppressed. "
              f"Re-run with --apply to commit.")
    print(f"\nrun report: {path}")
    if not report["balanced"]:
        print(led.render(), file=sys.stderr)
        for e in report["unbalanced"]:
            print(e, file=sys.stderr)
    return report


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python3 -m tools.ingest.review", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render", help="render each personalized pick's email into Attio "
                                      "for approval; dry run unless --apply")
    r.add_argument("routing", help="the planner's routing.json (person_campaign, person_vars)")
    r.add_argument("--apply", action="store_true",
                   help="write send_vars / review_email / hook_status (default: dry run)")
    r.add_argument("--label", default=None,
                   help="run report label (default: <batch>-review with --vars, "
                        "else review-<routing file name>)")
    r.add_argument("--vars", action="append", default=[], metavar="FILE",
                   help="a verified email 1 file (tools/research/runs/<run>-email1-verified.json) "
                        "for the per-lead picks; repeatable, one batch")
    r.add_argument("--max-drafts", type=int, default=MAX_DRAFTS, metavar="N",
                   help=f"cap on new drafts written this run, round-robin by level then "
                        f"campaign/pair (default {MAX_DRAFTS}; 0 = no cap, only on an "
                        f"explicit --max-drafts 0; Luka 2026-10-28)")
    args = p.parse_args(argv)
    if args.max_drafts < 0:
        # LOW (verifier, 2026-10-28): a negative cap admits all-but-|N| and
        # mis-reports `drafts_held` past the pending count; 0 (no cap) is
        # the only way down from the default.
        print(f"\nSTOP: --max-drafts must be 0 or more, got {args.max_drafts}")
        return 1

    with open(args.routing) as f:
        routing = json.load(f)
    try:
        email_vars, batch = load_email_vars(args.vars)
    except (OSError, ValueError) as e:
        print(f"\nSTOP: --vars: {e}")
        return 1
    try:
        attio = Attio(dry_run=not args.apply)
    except AttioError as e:
        print(f"\nSTOP — {e}")
        return 1
    # Review only ever reads campaigns, so the provider is always dry.
    provider = sending_provider.get(dry_run=True)
    label = args.label or (f"{batch}-review" if batch else
                           "review-" + os.path.splitext(os.path.basename(args.routing))[0])
    report = run(routing, attio, provider, label=label, apply=args.apply,
                 email_vars=email_vars if args.vars else None, batch=batch,
                 max_drafts=args.max_drafts)
    return 0 if report["balanced"] else 1


if __name__ == "__main__":
    sys.exit(main())
