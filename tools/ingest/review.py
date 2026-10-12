"""
R4/R7: the personalized email Luka approves, and the variables it is sent with.

    python3 -m tools.ingest.review render ROUTING.json             # dry run
    python3 -m tools.ingest.review render ROUTING.json --apply     # writes Attio
    python3 -m tools.ingest.review render ROUTING.json --label L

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
  is never touched, so a render never resets a hook approval.
- Anything else stops `review:not_personalized`; a LinkedIn pick
  `review:not_email`.

The variables are the ones the push sends (`dispatch.lead_payload` with
`send_vars`, resolved by `dispatch.resolve_required`). The copy is the
campaign's own, read from the sending provider (`provider.campaign`), the
same read pre-flight judges. Dispatch's gate is `push_hold`, which renders
the same way from the judged campaign's `steps`. The send never uses the
review text.

One ledger stage, `review` (`reasons.REVIEW_REASONS`). Every run writes
`tools/ingest/runs/<date>-<label>.json`, renders included. Dry by default.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone

from . import dispatch, preflight
from . import provider as sending_provider
from .attio import Attio, AttioError
from .ledger import Ledger, LedgerError
from .reasons import REVIEW_FLAGS, REVIEW_REASONS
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
    email may go; else (push code, why). It goes only when `send_vars` were
    written for this campaign (`dispatch.send_vars_for`) and have not
    expired, `hook_status` is approved, and the email rendered from
    `payload` (built with those `send_vars`) equals the stored
    `review_email`: approved means approved for this exact text."""
    if not send_vars:
        return "push:review_pending", f"no send_vars written for {campaign_name}"
    expires = send_vars.get(dispatch.SV_EXPIRES)
    if expires is not None and dispatch.fact_expired(expires, now):
        return "push:fact_expired", f"send_vars expired at {expires}"
    status = Attio.value(person, dispatch.HOOK_STATUS)
    if status == dispatch.REJECTED:
        return "push:review_rejected", "hook_status is 'rejected'"
    if status != dispatch.APPROVED:
        return "push:review_pending", f"hook_status is {status!r}"
    text, _ = render_email(campaign_name, variants, payload)
    if text != _norm(Attio.value(person, dispatch.REVIEW_EMAIL)):
        return "push:review_pending", "the approved review_email is not this render"
    return None


def _dump(send_vars: dict) -> str:
    return json.dumps(send_vars, sort_keys=True, ensure_ascii=False)


def render(routing: dict, attio, provider, ledger, *, now: datetime | None = None) -> dict:
    """Stage `review`: one row per person in `routing["person_campaign"]`,
    in that map's order. A pass is a person whose render Attio holds after
    this run (or would, dry). Every other row stops with a code from
    `REVIEW_REASONS`. Two reads of Attio (the people, their companies) and
    one campaign read per distinct campaign id; one write per person whose
    fields must change, a no-op in a dry run. `now` judges expiry (default:
    the clock)."""
    now = now or datetime.now(timezone.utc)
    stage = ledger.stage("review")
    picks = dispatch.routing_person_campaigns(routing)
    person_vars = dispatch.routing_person_vars(routing)
    person_expire = dispatch.routing_person_vars_expire(routing)
    channels = dispatch.routing_channels(routing)
    person_channels = dispatch.routing_person_channels(routing)
    stage.arrive(list(picks))

    by_reason: dict[str, int] = {}
    renders: list[dict] = []
    counts = {"written": 0, "unchanged": 0, "approval_kept": 0, "reset_to_draft": 0}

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
        researched = dispatch.uses_pick_vars(copy_vars)
        if not researched and "outreach_hook" not in copy_vars:
            stop(rid, "review:not_personalized", cid)
            continue

        ref = (person.get("values") or {}).get("company") or []
        company = companies.get(ref[0].get("target_record_id")) if ref else None
        name = campaign.name or cid
        status_before = Attio.value(person, dispatch.HOOK_STATUS)
        stored_text = _norm(Attio.value(person, dispatch.REVIEW_EMAIL))
        status_after, sv, outcome, flag = status_before, None, None, None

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
                # still send it: keep it until its facts expire.
                writes, sv, text, unfilled = {}, stored_sv, stored_text, []
                outcome = "approval_kept"
                flag = ("review:approval_kept", f"{rid} approved text kept until "
                                                f"{stored_sv.get(dispatch.SV_EXPIRES)}")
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
                # another lane) does not cover this one (2026-10-06).
                writes[dispatch.HOOK_STATUS] = dispatch.DRAFT
                status_after = dispatch.DRAFT
                outcome = "reset_to_draft"
                flag = ("review:reset_to_draft", f"{rid} was {status_before}, first render")

        if unfilled and outcome != "approval_kept":
            # A pick missing a variable (no listing researched yet, no opener
            # stamped yet) is held, never put in front of Luka half-filled;
            # dispatch would hold it push:missing_variable anyway (2026-10-06).
            stop(rid, "review:missing_variable", f"{rid} {', '.join(unfilled)}")
            continue
        if writes:
            try:
                attio.merge(PEOPLE, rid, writes)
            except Exception as e:      # noqa: BLE001
                stop(rid, "review:failed", f"{rid}: {e}"[:160])
                continue
            counts["written"] += 1
        if outcome:
            counts[outcome] += 1
        if flag:
            stage.flag(rid, *flag)
        if unfilled:
            stage.flag(rid, "review:unfilled_variable", f"{rid} {', '.join(unfilled)}")
        stage.pass_on(rid)
        renders.append({"record_id": rid, "campaign_id": cid, "campaign_name": name,
                        "status_before": status_before, "status_after": status_after,
                        "send_vars": sv, "unfilled": unfilled, "text": text})

    done_key = "would_write" if attio.dry_run else "written"
    return {"picks": len(picks), "rendered": len(renders), done_key: counts["written"],
            "unchanged": counts["unchanged"], "approval_kept": counts["approval_kept"],
            "reset_to_draft": counts["reset_to_draft"],
            "by_reason": by_reason, "renders": renders}


def run(routing: dict, attio, provider, *, label: str, apply: bool) -> dict:
    """Render, print a summary, persist the run report. Returns the report
    (`run_report` holds its path); the caller exits 1 when it is not
    balanced."""
    started = now_iso()
    led = Ledger("ingest", REVIEW_REASONS, REVIEW_FLAGS)
    ledger_errors: list[str] = []
    result = None
    try:
        result = render(routing, attio, provider, led)
    except LedgerError as e:
        ledger_errors.append(str(e))

    if result is not None:
        done = result.get("written", result.get("would_write", 0))
        verb = "written" if apply else "would write"
        print(f"REVIEW   {result['picks']} picks, {result['rendered']} personalized "
              f"rendered, {done} {verb}; {result['unchanged']} unchanged (status kept), "
              f"{result['approval_kept']} approval kept, "
              f"{result['reset_to_draft']} reset to draft")
        for code, n in sorted(result["by_reason"].items(), key=lambda kv: -kv[1]):
            print(f"         {n:6}  {code}")
    if not apply:
        print(f"\nDRY RUN — {attio.writes_skipped} Attio writes suppressed. "
              f"Re-run with --apply to commit.")

    path, report = write_report(tool="ingest", label=label, ledger=led, started=started,
                                ended=now_iso(), applied=apply,
                                ledger_errors=ledger_errors, extra={"review": result})
    report["run_report"] = path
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
                   help="run report label (default: review-<routing file name>)")
    args = p.parse_args(argv)

    with open(args.routing) as f:
        routing = json.load(f)
    try:
        attio = Attio(dry_run=not args.apply)
    except AttioError as e:
        print(f"\nSTOP — {e}")
        return 1
    # Review only ever reads campaigns, so the provider is always dry.
    provider = sending_provider.get(dry_run=True)
    label = args.label or "review-" + os.path.splitext(os.path.basename(args.routing))[0]
    report = run(routing, attio, provider, label=label, apply=args.apply)
    return 0 if report["balanced"] else 1


if __name__ == "__main__":
    sys.exit(main())
