"""R4/R7 (context/process/16-research-driven-allocation.md; decisions.md
2026-10-05, "Send-time variables live on the person as one `send_vars`
field"): `tools.ingest.review render` and dispatch's approval gate
(`review.push_hold`). Fixtures only, no network:

    python3 -m tools.ingest.test_review

Imports the shared fakes from test_ingest.py (safe: its tests run only under
its own `__main__` guard), as test_dispatch_cap.py does.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

from . import review
from .dispatch import (PEOPLE_KEY, PERSON_CAMPAIGN_KEY, PERSON_CHANNEL_KEY, PERSON_VARS_EXPIRE_KEY,
                       PERSON_VARS_KEY, Dispatcher, read_send_vars, segment_key, verdict)
from .ledger import Ledger
from .reasons import REVIEW_FLAGS, REVIEW_REASONS
from .test_ingest import _ICP, _FakeAttio, _FakeInstantly, _campaign, _company, _person
from .test_person_vars import (FUTURE, LISTING, PAST, SLOW, SLOW_NAME, _Capturing, _camp,
                               approve, send_vars)
from .test_run_isolation import isolated_runs, real_runs_snapshot

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


PLAIN = _camp("cid-plain", "content/Leasing/L4/C-suite/11-250/advice",
              "a thought for {{firstName}}", "Hi {{firstName}}, no research in this one.")
HOOK = _camp("cid-hook", "podcast/L4/Owner/11-250/guest-invite",
             "hi {{firstName}}", "{{outreach_hook}}, would you join us?")
CAMPAIGNS = {"cid-slow": SLOW, "cid-plain": PLAIN, "cid-hook": HOOK}

SLOW_TEXT = (f"Campaign: {SLOW_NAME}\n\n"
             "Subject: 221 Lime St\n\n"
             "Hi Mia, 221 Lime St has been on the market 75 days. Dana would know.")
HOOK_TEXT = ("Campaign: podcast/L4/Owner/11-250/guest-invite\n\n"
             "Subject: hi Eve\n\nloved your episode, would you join us?")
NOW = datetime(2026, 10, 6, 12, 0, tzinfo=timezone.utc)


class _Provider(_FakeInstantly):
    """Serves the campaigns above; a what-if placeholder id raises, the way
    a real provider read of a non-numeric id can."""

    def campaign(self, cid):
        if cid.startswith("whatif-"):
            raise RuntimeError(f"GET /campaigns/{cid} -> 400")
        return super().campaign(cid)


def _status(person: dict, status: str | None = None, text: str | None = None,
            sv: dict | None = None) -> dict:
    if status is not None:
        person["values"]["hook_status"] = [{"option": {"title": status}}]
    if text is not None:
        person["values"]["review_email"] = [{"value": text}]
    if sv is not None:
        person["values"]["send_vars"] = [{"value": json.dumps(sv)}]
    return person


def _mia(**kw) -> dict:
    return _status(_person("p1", "Mia", "Ruiz", "mia@x.example", company="co-1", hook=None), **kw)


def _routing(facts: dict | None = None, expires: str | None = FUTURE) -> dict:
    routing = {PERSON_CAMPAIGN_KEY: {"p1": "cid-slow"},
               PERSON_VARS_KEY: {"p1": LISTING if facts is None else facts}}
    if expires is not None:
        routing[PERSON_VARS_EXPIRE_KEY] = {"p1": expires}
    return routing


def _render(people, routing, *, dry_run=True, fail_merge_ids=()):
    attio = _FakeAttio(people, [_company(f"co-{i}") for i in range(1, 7)], [], dry_run=dry_run,
                       fail_merge_ids=fail_merge_ids)
    led = Ledger("ingest", REVIEW_REASONS, REVIEW_FLAGS)
    result = review.render(routing, attio, _Provider(CAMPAIGNS), led, now=NOW)
    return result, attio, led


def _stage(led: Ledger) -> dict:
    return led.to_dict()[0]


def _flags(led: Ledger) -> list[str]:
    return [f["reason"] for f in _stage(led)["flags"]]


# ------------------------------------------------------------- the render

def _six():
    people = [
        _mia(),                                                           # facts -> rendered
        _person("p2", "Ben", "Ode", "ben@x.example", company="co-2", hook=None),   # plain copy
        _person("p3", "Cy", "Lo", "cy@x.example", company="co-3"),       # what-if placeholder
        _person("p4", "Di", "Ma", "di@x.example", company="co-4"),       # LinkedIn
        _person("p5", "Eve", "Ng", "eve@x.example", company="co-5", hook="loved your episode"),
    ]
    routing = {
        PERSON_CAMPAIGN_KEY: {"p1": "cid-slow", "p2": "cid-plain", "p3": "whatif-row-6",
                              "p4": "cid-hook", "p5": "cid-hook", "p-ghost": "cid-slow"},
        PERSON_VARS_KEY: {"p1": LISTING},
        PERSON_VARS_EXPIRE_KEY: {"p1": FUTURE},
        PERSON_CHANNEL_KEY: {"p4": "LinkedIn"},
    }
    return people, routing


def test_render_dry_writes_nothing_and_accounts_for_everyone() -> None:
    people, routing = _six()
    result, attio, led = _render(people, routing)
    stage = _stage(led)
    check("balanced", led.balanced(), True)
    check("six picks arrive, two personalized pass",
          (stage["arrived"], stage["passed"]), (6, 2))
    check("every other pick stops with its reason",
          {r["id"]: r["reason"] for r in stage["stopped"]},
          {"p2": "review:not_personalized", "p3": "review:no_campaign_copy",
           "p4": "review:not_email", "p-ghost": "review:no_person"})
    check("dry: nothing written", attio.merges, [])
    check("dry: two writes suppressed", attio.writes_skipped, 2)
    check("dry: would_write counted", result["would_write"], 2)
    texts = {r["record_id"]: r["text"] for r in result["renders"]}
    check("the listing pick renders subject + step-1 body with built-ins and its facts",
          texts["p1"], SLOW_TEXT)
    check("the hook pick renders its outreach_hook", texts["p5"], HOOK_TEXT)


def test_render_apply_writes_send_vars_text_and_draft() -> None:
    """p5's hook-only first-render reset is a safety demotion the cap never
    holds (HIGH, WAVE 4a): it writes inline as the main loop reaches it,
    BEFORE p1's researched draft (held for the cap, written after the main
    loop) — so the two merges land in reverse-of-pick order. The write
    content, not its position, is what this pins; `by_id` makes the check
    order-independent."""
    people, routing = _six()
    result, attio, led = _render(people, routing, dry_run=False)
    by_id = {m[1]: m for m in attio.merges}
    check("apply: the listing pick gets send_vars, review_email and hook_status draft; "
          "the hook pick's first render resets its older approval to draft",
          by_id,
          {"p1": ("people", "p1", {"send_vars": json.dumps(send_vars(), sort_keys=True),
                                   "review_email": SLOW_TEXT, "hook_status": "draft"}),
           "p5": ("people", "p5", {"review_email": HOOK_TEXT, "hook_status": "draft"})})
    check("apply: written counted", result["written"], 2)
    check("send_vars carry the facts, the campaign row and the expiry",
          json.loads(by_id["p1"][2]["send_vars"]), send_vars())


def test_unchanged_render_keeps_the_status_and_a_changed_one_resets_it() -> None:
    cases = (
        # (status before, text before, written, status after, flag)
        ("approved", SLOW_TEXT, False, "approved", "review:unchanged"),
        ("rejected", SLOW_TEXT, False, "rejected", "review:unchanged"),
        ("draft", SLOW_TEXT, False, "draft", "review:unchanged"),
        (None, SLOW_TEXT, True, "draft", None),
        ("rejected", "something else", True, "draft", "review:reset_to_draft"),
    )
    for status, text, written, after, flag in cases:
        label = f"{status} / {'same' if text == SLOW_TEXT else 'changed'} text"
        person = _mia(status=status, text=text, sv=send_vars())
        result, attio, led = _render([person], _routing(), dry_run=False)
        check(f"{label}: written", bool(attio.merges), written)
        if written:
            check(f"{label}: wrote the new text as draft", attio.merges[0][2]["hook_status"],
                  "draft")
        check(f"{label}: status after", result["renders"][0]["status_after"], after)
        check(f"{label}: flag", _flags(led), [flag] if flag else [])
        check(f"{label}: passes", _stage(led)["passed"], 1)

    trailing = SLOW_TEXT.replace("\n", "\r\n") + "  \n"
    _, attio, _ = _render([_mia(status="approved", text=trailing, sv=send_vars())], _routing(),
                          dry_run=False)
    check("line endings and trailing spaces are not a change", attio.merges, [])

    # Same text, fresher facts (a later expiry): the verdict stands, only
    # send_vars move.
    _, attio, led = _render([_mia(status="approved", text=SLOW_TEXT,
                                  sv=send_vars(expires="2026-10-07"))],
                            _routing(expires="2026-10-08"), dry_run=False)
    check("same text, fresher send_vars: only send_vars written, approval kept",
          attio.merges, [("people", "p1", {"send_vars": json.dumps(
              send_vars(expires="2026-10-08"), sort_keys=True)})])
    check("flagged unchanged", _flags(led), ["review:unchanged"])


def test_an_approval_stands_while_it_is_sendable() -> None:
    """Finding 2 (2026-10-05 review): research runs every day and a
    with-days listing gains a day each time. An approved email that dispatch
    would still send (same campaign, facts unexpired) is kept; without this
    the slow-listing chain head could never be sent."""
    def mia_approved(sv):
        person = _mia()
        return approve(person, _company("co-1"), sv)

    next_day = {**LISTING, "listing_days": "76"}
    result, attio, led = _render([mia_approved(send_vars(expires="2026-10-07"))],
                                 _routing(next_day, "2026-10-08"), dry_run=False)
    check("approved, fresh: nothing written, the approval stands", attio.merges, [])
    check("flagged approval_kept", _flags(led), ["review:approval_kept"])
    check("counted", result["approval_kept"], 1)
    check("the render reports what Attio holds",
          (result["renders"][0]["text"], result["renders"][0]["send_vars"]["listing_days"]),
          (SLOW_TEXT, "75"))

    # DS-6: an approval never expires. Past its facts' expiry the approved
    # email still stands (Luka 2026-10-25: "Approved emails dispatch as
    # they are even if a week late").
    _, attio, led = _render([mia_approved(send_vars(expires="2026-10-06"))],
                            _routing(next_day, "2026-10-08"), dry_run=False)
    check("approved + past expiry: nothing written, the approval stands", attio.merges, [])
    check("approved + past expiry: flagged approval_kept", _flags(led), ["review:approval_kept"])

    # Approved for another campaign (the chain fell back): a new email.
    other = send_vars(campaign="sales/Leasing/L4/C-suite/11-250/listing-named")
    person = _mia(status="approved", text=SLOW_TEXT, sv=other)
    _, attio, _ = _render([person], _routing(next_day, "2026-10-08"), dry_run=False)
    check("another campaign's approval does not carry over",
          attio.merges[0][2]["hook_status"], "draft")

    # Draft stays draft: nothing approved to keep.
    _, attio, _ = _render([_mia(status="draft", text=SLOW_TEXT, sv=send_vars())],
                          _routing(next_day), dry_run=False)
    check("a draft with new facts is rewritten",
          "76 days" in attio.merges[0][2]["review_email"], True)


def test_hook_only_render_never_touches_hook_status() -> None:
    """Finding 4 (2026-10-05 review): hook copy keeps today's rule once
    Luka has seen an email: the render writes the text for him to read and
    never resets his approval. 2026-10-06: a FIRST render (no email shown
    yet) does reset an older approval, which was given for a hook alone
    (e.g. September, another lane), never for this email."""
    eve = _status(_person("p5", "Eve", "Ng", "eve@x.example", company="co-5",
                          hook="loved your episode"), status="approved")
    routing = {PERSON_CAMPAIGN_KEY: {"p5": "cid-hook"}, PERSON_VARS_KEY: {}}
    result, attio, led = _render([eve], routing, dry_run=False)
    check("first render of an old approval: review_email written, back to draft", attio.merges,
          [("people", "p5", {"review_email": HOOK_TEXT, "hook_status": "draft"})])
    check("flagged reset_to_draft", [f["reason"] for f in _stage(led)["flags"]],
          ["review:reset_to_draft"])
    _status(eve, status="approved")

    _status(eve, text="an older hook text")
    _, attio, led = _render([eve], routing, dry_run=False)
    check("changed text: review_email only, hook_status never written", attio.merges,
          [("people", "p5", {"review_email": HOOK_TEXT})])


def test_unfilled_variable_is_held_not_written() -> None:
    result, attio, led = _render([_mia()], _routing({"listing_name": "221 Lime St",
                                                     "l3_first_name": "Dana"}), dry_run=False)
    check("held review:missing_variable, naming the variable",
          [(s["reason"], s["detail"]) for s in _stage(led)["stopped"]],
          [("review:missing_variable", "p1 listing_days")])
    check("nothing written, nothing rendered for Luka", (attio.merges, result["renders"]), ([], []))
    check("balanced", led.balanced(), True)


def test_do_not_contact_is_never_rendered() -> None:
    mia = _mia()
    mia["values"]["do_not_contact"] = [{"value": True}]
    result, attio, led = _render([mia], _routing({**LISTING, "listing_days": "80"}), dry_run=False)
    check("do-not-contact stops review:do_not_contact, nothing written",
          ([s["reason"] for s in _stage(led)["stopped"]], attio.merges, result["renders"]),
          (["review:do_not_contact"], [], []))


def test_failed_write_stops_and_counts_nothing() -> None:
    result, attio, led = _render([_mia(status="approved", text="old", sv=send_vars())],
                                 _routing({**LISTING, "listing_days": "80"}, PAST),
                                 dry_run=False, fail_merge_ids={"p1"})
    check("stops review:failed", [r["reason"] for r in _stage(led)["stopped"]], ["review:failed"])
    check("balanced", led.balanced(), True)
    check("nothing counted", (result["written"], result["reset_to_draft"]), (0, 0))


def test_cli_run_persists_the_report() -> None:
    people, routing = _six()
    before = real_runs_snapshot()
    with isolated_runs():
        attio = _FakeAttio(people, [_company(f"co-{i}") for i in range(1, 7)], [])
        report = review.run(routing, attio, _Provider(CAMPAIGNS), label="review-fixture",
                            apply=False)
        with open(report["run_report"]) as f:
            on_disk = json.load(f)
    check("report balanced", report["balanced"], True)
    check("persisted with the renders", len(on_disk["report"]["review"]["renders"]), 2)
    check("persisted the stops", sorted(r["reason"] for r in on_disk["stages"][0]["stopped"]),
          ["review:no_campaign_copy", "review:no_person", "review:not_email",
           "review:not_personalized"])
    check("never touched the real runs directory", real_runs_snapshot(), before)


# --------------------------------------------------------- the dispatch gate

def _gate_run(people_spec, *, campaigns=CAMPAIGNS):
    """One Email pick per spec row `(rid, cid, mutate)`, one company each;
    `mutate(person, company)` sets the person's review fields."""
    people, companies = [], []
    for rid, cid, mutate in people_spec:
        co = _company(f"co-{rid}")
        hook = "loved your episode" if cid == "cid-hook" else None
        person = _person(rid, rid.title(), "X", f"{rid}@x.example", company=f"co-{rid}",
                         hook=hook, hook_status=None)
        mutate(person, co)
        people.append(person)
        companies.append(co)
    key = segment_key(people[0], companies[0])[0]
    routing = {
        key: {"campaigns": ["cid-slow", "cid-plain", "cid-hook"], "require": ["firstName"],
              "require_by_campaign": {"cid-slow": ["firstName", "listing_name", "listing_days",
                                                   "l3_first_name"]}},
        PEOPLE_KEY: [rid for rid, _, _ in people_spec],
        PERSON_CAMPAIGN_KEY: {rid: cid for rid, cid, _ in people_spec},
        PERSON_VARS_KEY: {},
    }
    attio = _FakeAttio(people, companies, [], dry_run=False)
    inst = _FakeInstantly(campaigns, dry_run=False)
    report = Dispatcher(attio, inst, icp=_ICP).execute(routing, write_run_report=False)
    push = next(s for s in report["ledger"] if s["name"] == "push")
    return report, push, attio


def _approved(person, co):
    approve(person, co, send_vars())


def _with(status=None, text=None, sv=None):
    def mutate(person, co):
        _status(person, status=status, text=text, sv=sv)
    return mutate


def test_gate_outcomes() -> None:
    report, push, attio = _gate_run((
        ("g-ok", "cid-slow", _approved),
        ("g-draft", "cid-slow", _with("draft", SLOW_TEXT, send_vars())),
        ("g-rej", "cid-slow", _with("rejected", SLOW_TEXT, send_vars())),
        # Finding 1: approved, but no rendered email stored.
        ("g-notext", "cid-slow", _with("approved", None, send_vars())),
        # Finding 1: approved for text that is not what this push renders.
        ("g-stale", "cid-slow", _with("approved", SLOW_TEXT.replace("75", "74"), send_vars())),
        ("g-nosv", "cid-slow", _with("approved", SLOW_TEXT)),
        ("g-plain", "cid-plain", _with()),
        # Finding 4: a hook pick on today's rule, no review fields at all.
        ("g-hook", "cid-hook", _with("approved")),
    ))
    check("balanced", (report["balanced"], report["unbalanced"]), (True, []))
    check("only the approved, matching render passes; hook and plain picks are not gated",
          {r["id"]: r["reason"] for r in push["stopped"]},
          {"g-draft": "push:review_pending", "g-rej": "push:review_rejected",
           "g-notext": "push:review_pending", "g-stale": "push:review_pending",
           "g-nosv": "push:review_pending"})
    check("three pushed", sorted(pid for kind, pid in attio.log if kind == "create"),
          ["g-hook", "g-ok", "g-plain"])
    check("held_review counted", report["held_review"], 5)
    check("held picks keep their queue entries",
          sorted(e for kind, e in attio.log if kind == "delete"),
          ["e-g-hook", "e-g-ok", "e-g-plain"])


def test_gate_catches_copy_changed_after_approval() -> None:
    """Approved means approved for this exact text: copy edited at the
    provider after Luka approved holds the pick."""
    edited = _camp("cid-slow", SLOW_NAME, "{{listing_name}}",
                   "Hey {{firstName}}, {{listing_name}}: {{listing_days}} days. "
                   "{{l3_first_name}} would know.")
    report, push, _ = _gate_run((("g-ok", "cid-slow", _approved),),
                                campaigns={**CAMPAIGNS, "cid-slow": edited})
    check("held push:review_pending", {r["id"]: r["reason"] for r in push["stopped"]},
          {"g-ok": "push:review_pending"})


def test_failed_render_never_sends_unseen_text() -> None:
    """Finding 1's scenario end to end: day 1 approved; day 2's routing
    carries new facts and the render's Attio write fails. Dispatch sends
    what Luka approved (or holds it once expired), never the new facts."""
    def mia_approved(expires):
        return approve(_mia(), _company("co-1"), send_vars(expires=expires))

    day2 = {"listing_name": "9 Oak Ave", "listing_days": "12", "l3_first_name": "Dana"}
    # DS-6: approved never expires, so a past expiry pushes the approved text too.
    for expires, want in ((FUTURE, "221 Lime St"), (PAST, "221 Lime St")):
        mia = mia_approved(expires)
        _render([mia], _routing(day2, FUTURE), dry_run=False, fail_merge_ids={"p1"})
        check(f"{expires}: the render did not change Attio", read_send_vars(mia)["listing_name"],
              "221 Lime St")
        key = segment_key(mia, _company("co-1"))[0]
        routing = {key: {"campaigns": ["cid-slow"], "require": ["firstName"]},
                   PEOPLE_KEY: ["p1"], PERSON_CAMPAIGN_KEY: {"p1": "cid-slow"},
                   PERSON_VARS_KEY: {"p1": day2}, PERSON_VARS_EXPIRE_KEY: {"p1": FUTURE}}
        attio = _FakeAttio([mia], [_company("co-1")], [], dry_run=False)
        inst = _Capturing(CAMPAIGNS, dry_run=False)
        report = Dispatcher(attio, inst, icp=_ICP).execute(routing, write_run_report=False)
        push = next(s for s in report["ledger"] if s["name"] == "push")
        sent = {email: lead["custom_variables"].get("listing_name")
                for email, (_, lead) in inst.payloads.items()}
        if want:
            check(f"{expires}: pushed the approved listing", sent, {"mia@x.example": want})
        else:
            check(f"{expires}: held push:fact_expired, nothing sent",
                  ({r["id"]: r["reason"] for r in push["stopped"]}, sent),
                  ({"p1": "push:fact_expired"}, {}))


def test_review_and_expiry_holds_are_not_a_failed_batch() -> None:
    """Day one of R7: nobody is approved yet, so nobody is routed. A lead
    pre-flight held elsewhere in the batch must not turn that into
    `PRE-FLIGHT FAILED` (exit 1 stops the loop's day). Finding 5: the same
    for picks held only because their facts expired."""
    base = {"balanced": True, "routed": 0, "pushed": 0,
            "preflight": {"campaigns": {"cid-slow": {"ok": True, "failures": []}},
                          "leads": {"failures": [{"record_id": "x", "code": "hook"}]}}}
    check("lead failures, nobody routed, nobody held: exit 1 as before",
          verdict({**base, "held_review": 0, "held_fact_expired": 0})[0], 1)
    check("lead failures, nobody routed, picks waiting on review: exit 0",
          verdict({**base, "held_review": 2})[0], 0)
    check("lead failures, nobody routed, picks held on expired facts: exit 0",
          verdict({**base, "held_fact_expired": 2})[0], 0)


def test_render_greets_by_greeting_first_name() -> None:
    """Test batch 2026-10-10: "Hi C," went to C David Barton. The review text
    is rendered from dispatch's own payload, so it greets "David"; a lone
    initial leaves nothing to greet and is held, never shown half-filled."""
    barton = _person("p1", "C", "Barton", "barton@x.example", company="co-1",
                     hook="loved your episode")
    barton["values"]["name"][0]["full_name"] = "C David Barton"
    lone = _person("p2", "J", "", "j@x.example", company="co-2", hook="loved your episode")
    routing = {PERSON_CAMPAIGN_KEY: {"p1": "cid-hook", "p2": "cid-hook"}}
    result, _, led = _render([barton, lone], routing)
    check("C David Barton's review email greets David",
          [r["text"] for r in result["renders"]],
          [HOOK_TEXT.replace("hi Eve", "hi David")])
    check("a lone initial is held, not rendered half-filled",
          [(r["id"], r["reason"]) for r in _stage(led)["stopped"]],
          [("p2", "review:missing_variable")])


def test_email_pick_with_no_address_is_never_rendered() -> None:
    """An Email pick whose person has no `email_addresses` stops
    `review:no_email` right after the people read, nothing written; a
    LinkedIn pick with no address keeps its own path (`review:not_email`)."""
    no_address = _person("p1", "Mia", "Ruiz", None, verified=None, company="co-1", hook=None)
    li_no_address = _person("p4", "Di", "Ma", None, verified=None, company="co-4")
    routing = {PERSON_CAMPAIGN_KEY: {"p1": "cid-slow", "p4": "cid-hook"},
               PERSON_VARS_KEY: {"p1": LISTING}, PERSON_VARS_EXPIRE_KEY: {"p1": FUTURE},
               PERSON_CHANNEL_KEY: {"p4": "LinkedIn"}}
    result, attio, led = _render([no_address, li_no_address], routing, dry_run=False)
    check("no address: Email pick stops review:no_email, LinkedIn pick keeps review:not_email",
          {r["id"]: r["reason"] for r in _stage(led)["stopped"]},
          {"p1": "review:no_email", "p4": "review:not_email"})
    check("no address: nothing rendered, nothing written",
          (result["renders"], attio.merges), ([], []))
    check("no address: balanced", led.balanced(), True)


# ------------------------------------------------- review render v2 (RV-1)
#
# Sales hook x magnet (F13, F11.9, F13.8, F13.10, F13.11, F23.11): a pick
# routed to a per-lead campaign ({{subject_1}}/{{email_1}}/{{email_2}}/
# {{email_3}}) is rendered from the verified email 1 file, never from
# `dispatch.lead_payload`.

MAG_NAME = "sales/Leasing/L4/C-suite/11-250/magnet"
MAG = _campaign(id="cid-mag", name=MAG_NAME, sequences=[{"steps": [
    {"type": "email", "delay": 3, "delay_unit": "days",
     "variants": [{"subject": "{{subject_1}}", "body": "{{email_1}}"}]},
    {"delay": 5, "delay_unit": "days", "variants": [{"subject": "", "body": "{{email_2}}"}]},
    {"delay": 0, "delay_unit": "days", "variants": [{"subject": "", "body": "{{email_3}}"}]},
]}])
MAG2 = _campaign(id="cid-mag2", name=MAG_NAME, sequences=[{"steps": [
    {"type": "email", "delay": 3, "delay_unit": "days",
     "variants": [{"subject": "{{subject_1}}", "body": "{{email_1}}"},
                  {"subject": "{{subject_1}}", "body": "{{email_1}} b"}]},
    {"delay": 5, "delay_unit": "days", "variants": [{"subject": "", "body": "{{email_2}}"}]},
    {"delay": 0, "delay_unit": "days", "variants": [{"subject": "", "body": "{{email_3}}"}]},
]}])
# One magnet campaign per level (WAVE 4a draft cap, F26): same single-variant
# shape as MAG, so the cap's level round-robin has somewhere to draw from.
MAG_CIDS = {"L4": "cid-mag", "L3": "cid-mag-l3", "L2": "cid-mag-l2", "L1": "cid-mag-l1"}
MAG_NAMES = {lvl: f"sales/Leasing/{lvl}/C-suite/11-250/magnet" for lvl in MAG_CIDS}
MAG_NAMES["L4"] = MAG_NAME


def _mag_campaign(cid: str, name: str):
    return _campaign(id=cid, name=name, sequences=[{"steps": [
        {"type": "email", "delay": 3, "delay_unit": "days",
         "variants": [{"subject": "{{subject_1}}", "body": "{{email_1}}"}]},
        {"delay": 5, "delay_unit": "days", "variants": [{"subject": "", "body": "{{email_2}}"}]},
        {"delay": 0, "delay_unit": "days", "variants": [{"subject": "", "body": "{{email_3}}"}]},
    ]}])


PL_CAMPAIGNS = {**CAMPAIGNS, "cid-mag": MAG, "cid-mag2": MAG2,
                **{MAG_CIDS[lvl]: _mag_campaign(MAG_CIDS[lvl], MAG_NAMES[lvl])
                   for lvl in ("L3", "L2", "L1")}}
BATCH = "loop-oct26-b1"
HOOK_LINE = "I run a small property management company for my family's units."
MAGNET_LINE = "I recorded a short walkthrough of how we answer leasing calls, just say yes and I'll send it."
EMAIL_1 = f"Hi {{{{first_name}}}},\n\n{HOOK_LINE} {MAGNET_LINE}\n\nBest,\nLuka"
EMAIL_2 = "{{first_name}}, one more thing on leasing calls at {{company}}: most go unanswered after 6pm."
EMAIL_3 = "Last note from me, {{first_name}}. Happy to send the walkthrough whenever it suits."
SV_KEYS = ['_batch', '_campaign', '_config_version', '_hook_id', '_magnet_id',
           'email_1', 'email_2', 'email_3', 'subject_1']


def _vrow(**kw) -> dict:
    row = {"campaign_id": "cid-mag", "campaign_name": MAG_NAME, "subject_1": "leasing calls",
           "email_1": EMAIL_1, "email_2_template": EMAIL_2, "email_3_template": EMAIL_3,
           "values": {}, "hook_id": "H93", "magnet_id": "90", "config_version": "oc-3f9a1c2e7d",
           "pair_label": "H93 Who I am x 90 Walkthrough link", "verifier_note": "pass; reads well"}
    row.update(kw)
    return row


def _pl_person(rid="m1", first="Mia", last="Ruiz", company="co-m1", **kw) -> dict:
    return _status(_person(rid, first, last, f"{rid}@x.example", company=company, hook=None,
                           hook_status=None), **kw)


def _pl_render(people, rows, *, batch=BATCH, dry_run=False, company_name="Atrium Management Company",
               routing=None, fail_merge_ids=(), attio=None, max_drafts=review.MAX_DRAFTS):
    companies = [_company(f"co-{p['id']['record_id']}", name=company_name) for p in people]
    routing = routing or {PERSON_CAMPAIGN_KEY: {p["id"]["record_id"]: "cid-mag" for p in people}}
    attio = attio or _FakeAttio(people, companies, [], dry_run=dry_run, fail_merge_ids=fail_merge_ids)
    led = Ledger("ingest", REVIEW_REASONS, REVIEW_FLAGS)
    result = review.render(routing, attio, _Provider(PL_CAMPAIGNS), led, now=NOW,
                           email_vars=rows, batch=batch, max_drafts=max_drafts)
    return result, attio, led


def test_v2_writes_the_three_fields() -> None:
    result, attio, led = _pl_render([_pl_person()], {"m1": _vrow()})
    check("v2: balanced, one pass", (led.balanced(), _stage(led)["passed"]), (True, 1))
    check("v2: one write of the three fields",
          [sorted(w[2]) for w in attio.merges], [["hook_status", "review_email", "send_vars"]])
    w = attio.merges[0][2]
    sv = json.loads(w["send_vars"])
    check("v2: send_vars carries exactly the frozen keys (no _expires_at)", sorted(sv), SV_KEYS)
    check("v2: hidden ids and the batch from the verified file",
          (sv["_campaign"], sv["_hook_id"], sv["_magnet_id"], sv["_config_version"], sv["_batch"]),
          (MAG_NAME, "H93", "90", "oc-3f9a1c2e7d", BATCH))
    check("v2: hook_status draft", w["hook_status"], "draft")
    lines = w["review_email"].split("\n")
    check("v2: review_email is the 3 headers, a blank, Subject, a blank, then Hi <First>,",
          lines[:7], [f"Campaign: {MAG_NAME}", "Pair: H93 Who I am x 90 Walkthrough link",
                      "Verifier: pass; reads well", "", "Subject: leasing calls", "", "Hi Mia,"])
    check("v2: the body after the greeting is the verified line, word for word",
          lines[8], f"{HOOK_LINE} {MAGNET_LINE}")
    check("v2: render row carries outcome rendered", result["renders"][0]["outcome"], "rendered")
    check("v2: email_1 in send_vars is the review body", sv["email_1"],
          f"Hi Mia,\n\n{HOOK_LINE} {MAGNET_LINE}\n\nBest,\nLuka")


def test_v2_first_name_and_short_company() -> None:
    barton = _pl_person("m1", "C", "Barton")
    barton["values"]["name"][0]["full_name"] = "C David Barton"
    row = _vrow(subject_1="{{first_name}}, quick one",
                email_1="Hi {{first_name}},\n\n" + HOOK_LINE + " {{first_name}}, just say yes.\n\nBest,\nLuka")
    result, attio, _ = _pl_render([barton], {"m1": row})
    sv = json.loads(attio.merges[0][2]["send_vars"])
    check("F13.11: C David Barton is David in the subject, greeting and magnet line",
          (sv["subject_1"], sv["email_1"].split("\n")[0], "David, just say yes." in sv["email_1"]),
          ("David, quick one", "Hi David,", True))
    check("F13.10: email_2 fills the SHORT company and the first name",
          sv["email_2"], "David, one more thing on leasing calls at Atrium: most go unanswered after 6pm.")
    check("F13.10: the full company name is never rendered",
          "Atrium Management Company" in json.dumps(sv), False)
    _, attio, led = _pl_render([_pl_person()], {"m1": _vrow(email_2_template="Hi {{company_name}} team, a note.")})
    check("F13.10: a template naming {{company_name}} stops review:missing_variable",
          ([(r["reason"], r["detail"]) for r in _stage(led)["stopped"]], attio.merges),
          ([("review:missing_variable", "m1 company_name")], []))
    _, attio, led = _pl_render([_pl_person()], {"m1": _vrow(email_3_template="Bye {{favorite_color}}.")})
    check("F13.11: an unknown placeholder left stops review:missing_variable",
          [r["reason"] for r in _stage(led)["stopped"]], ["review:missing_variable"])
    _, attio, led = _pl_render([_pl_person()], {"m1": _vrow(subject_1="leasing at {{company}}")})
    check("F13.11: subject_1 gets only {{first_name}}; a {{company}} left (prepare's job) stops",
          [r["reason"] for r in _stage(led)["stopped"]], ["review:missing_variable"])
    _, attio, led = _pl_render([_pl_person()], {"m1": _vrow(values={"listing_name": "234 Happy Day Rd"},
                                                            email_2_template="About {{listing_name}}, {{first_name}}.")})
    check("emails 2-3 fill {{listing_name}} from the row's values",
          json.loads(attio.merges[0][2]["send_vars"])["email_2"], "About 234 Happy Day Rd, Mia.")


def test_v2_never_calls_lead_payload() -> None:
    def boom(*a, **k):
        raise AssertionError("lead_payload called for a magnet campaign render")
    saved = review.dispatch.lead_payload
    review.dispatch.lead_payload = boom
    try:
        result, attio, led = _pl_render([_pl_person()], {"m1": _vrow()})
    finally:
        review.dispatch.lead_payload = saved
    check("F13.11: a magnet campaign render never calls lead_payload (and passes)",
          (_stage(led)["passed"], len(attio.merges)), (1, 1))


def test_v2_stops() -> None:
    _, attio, led = _pl_render([_pl_person()], {})
    check("no verified row: review:no_email1, nothing written",
          ([r["reason"] for r in _stage(led)["stopped"]], attio.merges), (["review:no_email1"], []))
    routing = {PERSON_CAMPAIGN_KEY: {"m1": "cid-mag2"}}
    _, attio, led = _pl_render([_pl_person()], {"m1": _vrow(campaign_id="cid-mag2")}, routing=routing)
    check("2 step-1 variants: review:no_campaign_copy",
          [r["reason"] for r in _stage(led)["stopped"]], ["review:no_campaign_copy"])
    _, attio, led = _pl_render([_pl_person()], {"m1": _vrow(campaign_name="sales/Leasing/L3/Head/11-250/magnet")})
    check("F11.9: campaign_name differs from the provider's name: review:campaign_mismatch",
          [r["reason"] for r in _stage(led)["stopped"]], ["review:campaign_mismatch"])
    _, attio, led = _pl_render([_pl_person()], {"m1": _vrow(campaign_id="4123456")})
    check("row.campaign_id differs from the routed id: review:campaign_mismatch",
          ([r["reason"] for r in _stage(led)["stopped"]], attio.merges), (["review:campaign_mismatch"], []))


def _rendered_once(rid="m1", **row_kw):
    """The person as Attio holds them after one apply render of this batch."""
    person = _pl_person(rid, company=f"co-{rid}")
    _, attio, _ = _pl_render([person], {rid: _vrow(**row_kw)},
                             routing={PERSON_CAMPAIGN_KEY: {rid: "cid-mag"}})
    w = attio.merges[0][2]
    return _status(person, status=w["hook_status"], text=w["review_email"], sv=json.loads(w["send_vars"]))


def test_v2_approval_kept_and_reset() -> None:
    person = _rendered_once()
    _status(person, status="approved")
    result, attio, led = _pl_render([person], {"m1": _vrow(email_1=EMAIL_1.replace("small", "tiny"))})
    check("approved, same _batch: approval_kept, nothing written",
          (attio.merges, _flags(led), result["renders"][0]["outcome"]),
          ([], ["review:approval_kept"], "approval_kept"))
    result, attio, led = _pl_render([person], {"m1": _vrow()}, batch="loop-oct27-b1")
    check("approved, another batch: re-drafted, flagged reset_to_draft",
          (attio.merges[0][2]["hook_status"], json.loads(attio.merges[0][2]["send_vars"])["_batch"],
           _flags(led), result["renders"][0]["outcome"]),
          ("draft", "loop-oct27-b1", ["review:reset_to_draft"], "reset_to_draft"))
    person = _rendered_once()
    result, attio, led = _pl_render([person], {"m1": _vrow()})
    check("a draft re-run with the same row: unchanged, nothing written",
          (attio.merges, _flags(led), result["renders"][0]["outcome"]),
          ([], ["review:unchanged"], "unchanged"))
    _status(person, status="rejected")
    result, attio, led = _pl_render([person], {"m1": _vrow(verifier_note="pass; new note")})
    check("rejected, same email, only a new note: unchanged (his verdict stands)",
          (attio.merges, result["renders"][0]["outcome"]), ([], "unchanged"))


def test_v2_luka_edit_kept() -> None:
    person = _rendered_once()
    edited = person["values"]["review_email"][0]["value"].replace(
        HOOK_LINE, "My family runs a few buildings too? Anyway, I spend my days on leasing calls for PMs like you.")
    _status(person, text=edited.replace("\n", "\r\n"))
    stored_before = json.loads(json.dumps(person["values"]))
    result, attio, led = _pl_render([person], {"m1": _vrow(email_1=EMAIL_1.replace("small", "tiny"))})
    check("F13.8a: a Luka-edited draft re-run with a new hook line is kept byte for byte",
          (attio.merges, person["values"] == stored_before), ([], True))
    check("F13.8a: outcome luka_edit_kept, flag review:luka_edit_kept, still in renders",
          (result["renders"][0]["outcome"], _flags(led), [r["record_id"] for r in result["renders"]],
           result["luka_edit_kept"]),
          ("luka_edit_kept", ["review:luka_edit_kept"], ["m1"], 1))

    person = _rendered_once()
    result, attio, led = _pl_render([person], {"m1": _vrow(verifier_note="pass; second look, reads well")})
    check("F13.8b: an untouched draft re-run with only a new verifier note is re-drafted, not flagged",
          ("Verifier: pass; second look, reads well" in attio.merges[0][2]["review_email"],
           attio.merges[0][2]["hook_status"], _flags(led), result["renders"][0]["outcome"]),
          (True, "draft", [], "rendered"))

    person = _rendered_once()
    _status(person, text=person["values"]["review_email"][0]["value"].replace(
        "Subject: leasing calls", "Subject: your leasing calls"))
    result, attio, led = _pl_render([person], {"m1": _vrow()})
    check("F13.8c: a Subject-only edit counts as an edit",
          (attio.merges, result["renders"][0]["outcome"]), ([], "luka_edit_kept"))

    person = _rendered_once()
    _status(person, text=person["values"]["review_email"][0]["value"].replace("Subject: leasing calls\n", ""))
    result, attio, _ = _pl_render([person], {"m1": _vrow()})
    check("a deleted Subject line is Luka's edit too: kept (dispatch holds it per_lead_invalid)",
          (attio.merges, result["renders"][0]["outcome"]), ([], "luka_edit_kept"))

    person = _rendered_once()
    _status(person, text=person["values"]["review_email"][0]["value"].replace(HOOK_LINE, "Edited."))
    result, attio, _ = _pl_render([person], {"m1": _vrow()}, batch="loop-oct27-b1")
    check("an edit from ANOTHER batch is not kept: re-drafted for this batch",
          (len(attio.merges), result["renders"][0]["outcome"]), (1, "rendered"))


def test_v2_podcast_pick_in_the_same_routing_is_unchanged() -> None:
    eve = _person("p5", "Eve", "Ng", "eve@x.example", company="co-5", hook="loved your episode")
    routing = {PERSON_CAMPAIGN_KEY: {"p5": "cid-hook"}}
    alone, attio_alone, _ = _render([json.loads(json.dumps(eve))], routing, dry_run=False)
    mixed_routing = {PERSON_CAMPAIGN_KEY: {"p5": "cid-hook", "m1": "cid-mag"}}
    people = [json.loads(json.dumps(eve)), _pl_person()]
    companies = [_company("co-5"), _company("co-m1", name="Atrium Management Company")]
    attio = _FakeAttio(people, companies, [], dry_run=False)
    led = Ledger("ingest", REVIEW_REASONS, REVIEW_FLAGS)
    mixed = review.render(mixed_routing, attio, _Provider(PL_CAMPAIGNS), led, now=NOW,
                          email_vars={"m1": _vrow()}, batch=BATCH)
    check("a podcast pick next to a per-lead pick renders byte-identical to today",
          ([r for r in mixed["renders"] if r["record_id"] == "p5"], [m for m in attio.merges if m[1] == "p5"]),
          (alone["renders"], attio_alone.merges))
    check("every render row carries an outcome (the podcast pick's first render resets its old approval)",
          sorted(r["outcome"] for r in mixed["renders"]), ["rendered", "reset_to_draft"])


class _Boom(BaseException):
    """Stands in for a crash no handler expects (a killed process)."""


class _CrashingAttio(_FakeAttio):
    def merge(self, obj, record_id, values):
        if len(self.merges) >= 2:
            raise _Boom("render crashed after 2 writes")
        return super().merge(obj, record_id, values)


def test_v2_partial_report_on_a_crash() -> None:
    people = [_pl_person(f"m{i}", company=f"co-m{i}") for i in range(1, 5)]
    companies = [_company(f"co-m{i}", name="Atrium Management Company") for i in range(1, 5)]
    routing = {PERSON_CAMPAIGN_KEY: {p["id"]["record_id"]: "cid-mag" for p in people}}
    rows = {p["id"]["record_id"]: _vrow() for p in people}
    attio = _CrashingAttio(people, companies, [], dry_run=False)
    before = real_runs_snapshot()
    raised = False
    with isolated_runs() as tmp:
        import os as _os
        import contextlib as _cl
        import io as _io
        try:
            with _cl.redirect_stdout(_io.StringIO()), _cl.redirect_stderr(_io.StringIO()):
                review.run(routing, attio, _Provider(PL_CAMPAIGNS), label=f"{BATCH}-review",
                           apply=True, email_vars=rows, batch=BATCH)
        except _Boom:
            raised = True
        from . import report as report_mod
        path = report_mod.newest("review", BATCH)
        on_disk = json.load(open(path)) if path else {}
        check("F23.11: the crash is raised on, after the report is written", raised, True)
        check("F23.11: an applied report with partial: true and the 2 renders written",
              (on_disk.get("applied"), on_disk.get("partial"),
               [r["record_id"] for r in on_disk["report"]["review"]["renders"]]),
              (True, True, ["m1", "m2"]))
        _, _, problem = review.sales_send.review_report(BATCH)
        check("F23.11: readers see it as partial", problem, "partial")
        ok_attio = _FakeAttio(people, companies, [], dry_run=False)
        with _cl.redirect_stdout(_io.StringIO()):
            rep = review.run(routing, ok_attio, _Provider(PL_CAMPAIGNS), label=f"{BATCH}-review",
                             apply=True, email_vars=rows, batch=BATCH)
        check("a complete re-run writes partial: false", (rep["partial"], rep["report"]["review"]["rendered"]),
              (False, 4))
        check("the complete re-run is the newest review report",
              review.sales_send.review_report(BATCH)[2], None)
    check("never touched the real runs directory", real_runs_snapshot(), before)


def test_v2_cli_vars_and_label() -> None:
    import contextlib as _cl
    import io as _io
    import os as _os
    import tempfile as _tf
    from .test_ingest import _attio_class, _swap
    people = [_pl_person()]
    attio = _FakeAttio(people, [_company("co-m1", name="Atrium Management Company")], [], dry_run=True)

    class _SP:
        @staticmethod
        def get(**kw):
            return _Provider(PL_CAMPAIGNS)
    with _tf.TemporaryDirectory() as d, isolated_runs():
        rpath = _os.path.join(d, "routing.json")
        json.dump({PERSON_CAMPAIGN_KEY: {"m1": "cid-mag"}}, open(rpath, "w"))
        v1 = _os.path.join(d, "a-email1-verified.json")
        json.dump({"run_id": "a", "batch": BATCH, "config_version": "oc-1", "people": {"m1": _vrow()}},
                  open(v1, "w"))
        v2 = _os.path.join(d, "b-email1-verified.json")
        json.dump({"run_id": "b", "batch": "other-b2", "people": {}}, open(v2, "w"))
        out = _io.StringIO()
        with _swap(review, Attio=_attio_class(attio), sending_provider=_SP), _cl.redirect_stdout(out):
            code = review.main(["render", rpath, "--vars", v1])
        check("CLI --vars: exit 0", code, 0)
        check("CLI --vars: the default label is <batch>-review",
              f"-{BATCH}-review.json" in out.getvalue(), True)
        out = _io.StringIO()
        with _swap(review, Attio=_attio_class(attio), sending_provider=_SP), _cl.redirect_stdout(out):
            code = review.main(["render", rpath, "--vars", v1, "--vars", v2])
        check("CLI: --vars files of two batches stop", (code, "different batches" in out.getvalue()), (1, True))


# ------------------------------------------------------- draft cap (WAVE 4a)
#
# Luka 2026-10-28: "moving forward maximum of 10 drafts. no need for more."

def test_fair_admit_order_round_robins_levels_then_groups() -> None:
    """A pure trace of `_fair_admit_order`, no Attio involved: levels in
    L4,L3,L2,L1 order (L2 absent here), and within a level, round-robin
    across its groups before the plan's own order ever breaks a tie."""
    keys = [("L4", "a"), ("L4", "a"), ("L3", "a"), ("L4", "b"), ("L3", "a"), ("L1", "a")]
    order = review._fair_admit_order(keys)
    check("round robin: L4/a, L3/a, L1/a, L4/b, L3/a(2nd), L4/a(2nd)",
          order, [0, 2, 5, 3, 4, 1])


def _cap_people(counts: dict[str, int]):
    """`counts` e.g. `{'L4': 7, 'L3': 6, 'L2': 6, 'L1': 6}`: that many fresh
    per-lead picks per level, each its own hook x magnet pair, in the plan's
    own order (level by level, as `counts` iterates). Returns (people,
    person_campaign, email_vars) for `_pl_render`."""
    people, person_campaign, rows = [], {}, {}
    for lvl, n in counts.items():
        cid, name = MAG_CIDS[lvl], MAG_NAMES[lvl]
        for i in range(1, n + 1):
            rid = f"{lvl.lower()}-{i}"
            people.append(_pl_person(rid, company=f"co-{rid}"))
            person_campaign[rid] = cid
            rows[rid] = _vrow(campaign_id=cid, campaign_name=name,
                              hook_id=f"H{90 + i}", magnet_id=str(90 + i))
    return people, person_campaign, rows


def test_draft_cap_spreads_fairly_and_holds_the_rest() -> None:
    """25 fresh per-lead picks, the default cap (10): exactly 10 written,
    15 held `review:over_cap`, untouched; the 10 written spread across
    every level rather than draining L4 first."""
    from collections import Counter
    people, person_campaign, rows = _cap_people({"L4": 7, "L3": 6, "L2": 6, "L1": 6})
    result, attio, led = _pl_render(people, rows, routing={PERSON_CAMPAIGN_KEY: person_campaign})
    check("balanced", led.balanced(), True)
    check("25 arrive", _stage(led)["arrived"], 25)
    check("cap counters: 10 written, 15 held", (result["max_drafts"], result["drafts_written"],
                                                result["drafts_held"]), (10, 10, 15))
    check("exactly 10 render rows, 10 Attio writes, all hook_status draft",
          (len(result["renders"]), len(attio.merges),
           all(w[2].get("hook_status") == "draft" for w in attio.merges)),
          (10, 10, True))
    held = [r for r in _stage(led)["stopped"] if r["reason"] == "review:over_cap"]
    check("the other 15 stop review:over_cap, nothing else does", len(held), 15)
    levels = Counter(r["record_id"].split("-")[0].upper() for r in result["renders"])
    check("fair spread: every level represented, round-robin by level first",
          dict(levels), {"L4": 3, "L3": 3, "L2": 2, "L1": 2})


def test_draft_cap_never_holds_an_approval_or_luka_edit() -> None:
    """25 fresh picks (over the cap) alongside a person Luka already
    approved and a person Luka already edited, both from this batch: the
    cap counts them first (they are never drafts) and never holds them."""
    people, person_campaign, rows = _cap_people({"L4": 7, "L3": 6, "L2": 6, "L1": 6})

    approved = _rendered_once("appr-1")
    _status(approved, status="approved")
    edited = _rendered_once("edit-1")
    _status(edited, text=edited["values"]["review_email"][0]["value"].replace(
        HOOK_LINE, "A line Luka actually wrote."))

    people += [approved, edited]
    person_campaign["appr-1"] = person_campaign["edit-1"] = "cid-mag"
    rows["appr-1"] = _vrow()
    rows["edit-1"] = _vrow(email_1=EMAIL_1.replace("small", "tiny"))

    result, attio, led = _pl_render(people, rows, routing={PERSON_CAMPAIGN_KEY: person_campaign})
    check("27 arrive; the cap still only ever means 10 NEW drafts",
          (_stage(led)["arrived"], result["drafts_written"]), (27, 10))
    outcomes = {r["record_id"]: r["outcome"] for r in result["renders"]
               if r["record_id"] in ("appr-1", "edit-1")}
    check("the approval and the edit are both kept outside the cap",
          outcomes, {"appr-1": "approval_kept", "edit-1": "luka_edit_kept"})
    check("nothing written for either of them",
          [m for m in attio.merges if m[1] in ("appr-1", "edit-1")], [])
    check("12 render rows total: 10 new drafts + the approval + the edit",
          len(result["renders"]), 12)
    check("still 15 held review:over_cap among the 25 fresh picks",
          len([r for r in _stage(led)["stopped"] if r["reason"] == "review:over_cap"]), 15)


def test_max_drafts_zero_writes_everything() -> None:
    """`--max-drafts 0`, only on an explicit flag: no cap at all."""
    people, person_campaign, rows = _cap_people({"L4": 7, "L3": 6, "L2": 6, "L1": 6})
    result, attio, led = _pl_render(people, rows, routing={PERSON_CAMPAIGN_KEY: person_campaign},
                                    max_drafts=0)
    check("no cap: all 25 written, none held", (len(result["renders"]), len(attio.merges),
                                                result["drafts_held"]), (25, 25, 0))
    check("no over_cap stop exists", any(r["reason"] == "review:over_cap"
                                        for r in _stage(led)["stopped"]), False)
    check("balanced", led.balanced(), True)
    check("cap is falsy, so run() prints no cap line for this report", result["max_drafts"], 0)


def test_cli_max_drafts_flag() -> None:
    """The CLI wiring end to end: the default caps at `MAX_DRAFTS`
    (printed as a `cap N:` line) and an explicit `--max-drafts 0` lifts it,
    over the same 25-pick batch."""
    import contextlib as _cl
    import io as _io
    import os as _os
    import tempfile as _tf
    from .test_ingest import _attio_class, _swap
    people, person_campaign, rows = _cap_people({"L4": 7, "L3": 6, "L2": 6, "L1": 6})
    companies = [_company(f"co-{p['id']['record_id']}", name="Atrium Management Company")
                for p in people]

    class _SP:
        @staticmethod
        def get(**kw):
            return _Provider(PL_CAMPAIGNS)
    with _tf.TemporaryDirectory() as d, isolated_runs():
        rpath = _os.path.join(d, "routing.json")
        json.dump({PERSON_CAMPAIGN_KEY: person_campaign}, open(rpath, "w"))
        vpath = _os.path.join(d, "a-email1-verified.json")
        json.dump({"run_id": "a", "batch": BATCH, "people": rows}, open(vpath, "w"))

        attio = _FakeAttio(people, companies, [], dry_run=True)
        out = _io.StringIO()
        with _swap(review, Attio=_attio_class(attio), sending_provider=_SP), _cl.redirect_stdout(out):
            code = review.main(["render", rpath, "--vars", vpath])
        check("CLI default: exit 0, cap 10 line printed with the dry verb, nothing applied",
              (code, "cap 10: 10 would write, 15 held review:over_cap" in out.getvalue()), (0, True))

        attio2 = _FakeAttio(people, companies, [], dry_run=True)
        out = _io.StringIO()
        with _swap(review, Attio=_attio_class(attio2), sending_provider=_SP), _cl.redirect_stdout(out):
            code = review.main(["render", rpath, "--vars", vpath, "--max-drafts", "0"])
        check("CLI --max-drafts 0: exit 0, 25 personalized rendered, no cap line",
              (code, "25 personalized" in out.getvalue(), "cap " in out.getvalue()), (0, True, False))


def test_cli_max_drafts_rejects_negative() -> None:
    """LOW (verifier, 2026-10-28): a negative cap has no sane meaning (it
    would admit all-but-|N| and report a held count past what is pending);
    the CLI stops before it ever opens the routing file or Attio."""
    import contextlib as _cl
    import io as _io
    out = _io.StringIO()
    with _cl.redirect_stdout(out):
        code = review.main(["render", "/does/not/exist.json", "--max-drafts", "-1"])
    check("STOP, exit 1, routing file never opened", (code, "must be 0 or more" in out.getvalue()),
          (1, True))


def test_draft_cap_never_holds_a_hook_only_reset() -> None:
    """HIGH (verifier, 2026-10-28): a hook-only pick's FIRST render that
    resets an older decided `hook_status` to draft is the 2026-10-06
    safety guard ("a verdict given before Luka ever saw an email does not
    cover this one"), never a new draft to ration. Holding it over the cap
    would leave `hook_status: approved` with no `review_email` ever shown
    — and a hook-only pick's ONLY dispatch gate is pre-flight's bare
    `gate:hook_not_approved`, so dispatch would then send an email Luka
    never saw. 25 other picks sit well over the cap in the same run."""
    people, person_campaign, rows = _cap_people({"L4": 7, "L3": 6, "L2": 6, "L1": 6})
    eve = _person("eve-h", "Eve", "Ng", "eve-h@x.example", company="co-eve-h",
                  hook="loved your episode")   # hook_status defaults "approved"
    people.append(eve)
    person_campaign["eve-h"] = "cid-hook"

    result, attio, led = _pl_render(people, rows, routing={PERSON_CAMPAIGN_KEY: person_campaign})
    eve_write = next((m for m in attio.merges if m[1] == "eve-h"), None)
    check("the hook-only reset is written even though the batch is over the cap",
          eve_write[2] if eve_write else None,
          {"review_email": HOOK_TEXT, "hook_status": "draft"})
    check("eve never stops review:over_cap",
          any(r["id"] == "eve-h" for r in _stage(led)["stopped"]), False)
    check("eve is in renders with outcome reset_to_draft, flagged",
          next(r["outcome"] for r in result["renders"] if r["record_id"] == "eve-h"),
          "reset_to_draft")
    check("the 25 per-lead picks are capped exactly as before: 10 written, 15 held",
          (result["drafts_written"], result["drafts_held"]), (10, 15))
    check("26 arrive, 11 pass (10 capped drafts + eve's safety reset)",
          (_stage(led)["arrived"], _stage(led)["passed"]), (26, 11))


def test_draft_cap_counts_across_reruns_of_the_same_batch() -> None:
    """MEDIUM (verifier, 2026-10-28): decisions.md 2026-10-28's "at most 10
    drafts per round" is the whole batch, not one `render` invocation —
    dispatch.sh and approve_drafts tell the operator to re-run
    `review render --apply` on a missing or partial report, so a second
    run over the same batch is a normal path and must not draft 10 more
    on top of the first 10 (repro B: the newest report would otherwise
    hold 20 renders, which approve_drafts flips together)."""
    import contextlib as _cl
    import io as _io
    people, person_campaign, rows = _cap_people({"L4": 7, "L3": 6, "L2": 6, "L1": 6})
    routing = {PERSON_CAMPAIGN_KEY: person_campaign}
    companies = [_company(f"co-{p['id']['record_id']}", name="Atrium Management Company")
                for p in people]
    with isolated_runs():
        attio1 = _FakeAttio(people, companies, [], dry_run=False)
        with _cl.redirect_stdout(_io.StringIO()):
            rep1 = review.run(routing, attio1, _Provider(PL_CAMPAIGNS), label=f"{BATCH}-review",
                              apply=True, email_vars=rows, batch=BATCH)
        check("run 1: applied, 10 written", (rep1["applied"], rep1["report"]["review"]["drafts_written"]),
              (True, 10))

        # A second run over the SAME batch (e.g. a re-run after a missing
        # or partial report): the budget is already spent, even though
        # this fixture's Attio reports all 25 fresh again.
        attio2 = _FakeAttio(people, companies, [], dry_run=False)
        with _cl.redirect_stdout(_io.StringIO()):
            rep2 = review.run(routing, attio2, _Provider(PL_CAMPAIGNS), label=f"{BATCH}-review",
                              apply=True, email_vars=rows, batch=BATCH)
        check("run 2 on the same batch: nothing new written",
              (rep2["report"]["review"]["drafts_written"], len(attio2.merges)), (0, 0))
        check("run 2: all 25 stop review:over_cap, the budget is 0",
              len([s for s in rep2["stages"][0]["stopped"] if s["reason"] == "review:over_cap"]),
              25)

        # A different batch gets its own fresh budget.
        attio3 = _FakeAttio(people, companies, [], dry_run=False)
        with _cl.redirect_stdout(_io.StringIO()):
            rep3 = review.run(routing, attio3, _Provider(PL_CAMPAIGNS), label="other-b2-review",
                              apply=True, email_vars=rows, batch="other-b2")
        check("a different batch is unaffected: a fresh 10-draft budget",
              rep3["report"]["review"]["drafts_written"], 10)


def main() -> int:
    for fn in (
        test_render_dry_writes_nothing_and_accounts_for_everyone,
        test_render_apply_writes_send_vars_text_and_draft,
        test_unchanged_render_keeps_the_status_and_a_changed_one_resets_it,
        test_an_approval_stands_while_it_is_sendable,
        test_hook_only_render_never_touches_hook_status,
        test_unfilled_variable_is_held_not_written,
        test_do_not_contact_is_never_rendered,
        test_failed_write_stops_and_counts_nothing,
        test_cli_run_persists_the_report,
        test_gate_outcomes,
        test_gate_catches_copy_changed_after_approval,
        test_failed_render_never_sends_unseen_text,
        test_review_and_expiry_holds_are_not_a_failed_batch,
        test_render_greets_by_greeting_first_name,
        test_email_pick_with_no_address_is_never_rendered,
        test_v2_writes_the_three_fields,
        test_v2_first_name_and_short_company,
        test_v2_never_calls_lead_payload,
        test_v2_stops,
        test_v2_approval_kept_and_reset,
        test_v2_luka_edit_kept,
        test_v2_podcast_pick_in_the_same_routing_is_unchanged,
        test_v2_partial_report_on_a_crash,
        test_v2_cli_vars_and_label,
        test_fair_admit_order_round_robins_levels_then_groups,
        test_draft_cap_spreads_fairly_and_holds_the_rest,
        test_draft_cap_never_holds_an_approval_or_luka_edit,
        test_max_drafts_zero_writes_everything,
        test_cli_max_drafts_flag,
        test_cli_max_drafts_rejects_negative,
        test_draft_cap_never_holds_a_hook_only_reset,
        test_draft_cap_counts_across_reruns_of_the_same_batch,
    ):
        fn()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print("all review (R7) tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
