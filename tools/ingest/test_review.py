"""R4/R7 (context/process/16-research-driven-allocation.md; decisions.md
2026-10-05, "Send-time variables live on the person as one `send_vars`
field"): `tools.ingest.review render` and dispatch's approval gate
(`review.push_hold`). Fixtures only, no network:

    python3 -m tools.ingest.test_review

Imports the shared fakes from test_ingest.py (safe: its tests run only under
its own `__main__` guard), as test_dispatch_cap.py does.
"""
from __future__ import annotations

import collections
import copy
import json
import os
import subprocess
import sys
import types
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
    people, routing = _six()
    result, attio, led = _render(people, routing, dry_run=False)
    check("apply: the listing pick gets send_vars, review_email and hook_status draft; "
          "the hook pick's first render resets its older approval to draft "
          "(the cap writes new drafts after the loop, so compare per person)",
          sorted(attio.merges, key=lambda m: m[1]),
          [("people", "p1", {"send_vars": json.dumps(send_vars(), sort_keys=True),
                             "review_email": SLOW_TEXT, "hook_status": "draft"}),
           ("people", "p5", {"review_email": HOOK_TEXT, "hook_status": "draft"})])
    check("apply: written counted", result["written"], 2)
    check("send_vars carry the facts, the campaign row and the expiry",
          json.loads(next(m for m in attio.merges if m[1] == "p1")[2]["send_vars"]), send_vars())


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
PL_CAMPAIGNS = {**CAMPAIGNS, "cid-mag": MAG, "cid-mag2": MAG2}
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
               routing=None, fail_merge_ids=(), attio=None):
    companies = [_company(f"co-{p['id']['record_id']}", name=company_name) for p in people]
    routing = routing or {PERSON_CAMPAIGN_KEY: {p["id"]["record_id"]: "cid-mag" for p in people}}
    attio = attio or _FakeAttio(people, companies, [], dry_run=dry_run, fail_merge_ids=fail_merge_ids)
    led = Ledger("ingest", REVIEW_REASONS, REVIEW_FLAGS)
    result = review.render(routing, attio, _Provider(PL_CAMPAIGNS), led, now=NOW,
                           email_vars=rows, batch=batch)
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
    person = _pl_person(rid)
    _, attio, _ = _pl_render([person], {rid: _vrow(**row_kw)})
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


# ------------------------------------------- the draft cap (Luka 2026-10-28)
#
# "moving forward maximum of 10 drafts. no need for more": one render run
# writes at most review.MAX_DRAFTS NEW drafts, round-robin across levels
# L4, L3, L2, L1, then across campaigns / hook x magnet pairs, then plan
# order; the rest stop review:over_cap, nothing written. A final gate on
# new drafts only: every other outcome is written exactly as origin/main
# (BASE_SHA) writes it, which the tests below check by running BASE_SHA's
# own review.py on the same fixture.

BASE_SHA = "dfb4e16f"   # origin/main before the cap (wave 4b merged)
_BASE: list = []


def _base_review():
    """BASE_SHA's review.py loaded beside the current one (same package,
    same dispatch), or None when git can't serve it (a shallow clone): the
    pinned literals below still hold the line then."""
    if not _BASE:
        mod = None
        try:
            src = subprocess.run(["git", "show", f"{BASE_SHA}:tools/ingest/review.py"],
                                 capture_output=True, text=True, timeout=30, check=True,
                                 cwd=os.path.dirname(os.path.abspath(__file__))).stdout
            mod = types.ModuleType("tools.ingest._review_base")
            mod.__package__ = "tools.ingest"
            exec(compile(src, f"review.py@{BASE_SHA}", "exec"), mod.__dict__)
            if hasattr(mod, "MAX_DRAFTS"):
                mod = None          # not the pre-cap module: never compare against it
        except (OSError, subprocess.SubprocessError, SyntaxError):
            mod = None
        if mod is None:
            print(f"(review.py@{BASE_SHA} not available: checked against the pinned literals only)")
        _BASE.append(mod)
    return _BASE[0]


CAP_NAMES = {"L4": MAG_NAME, "L3": "sales/Leasing/L3/Head/11-250/magnet",
             "L2": "sales/Leasing/L2/Manager/11-250/magnet",
             "L1": "sales/Leasing/L1/Agent/11-250/magnet"}
CAP_CIDS = {"L4": "cid-mag", "L3": "cid-mag-l3", "L2": "cid-mag-l2", "L1": "cid-mag-l1"}
CAP_CAMPAIGNS = {**PL_CAMPAIGNS, **{
    CAP_CIDS[lv]: _campaign(id=CAP_CIDS[lv], name=CAP_NAMES[lv],
                            sequences=copy.deepcopy(MAG["sequences"]))
    for lv in ("L3", "L2", "L1")}}
# 25 new per-lead candidates in plan order, skewed the way a real round is:
# (rid prefix, level, hook, how many).
CAP_PLAN = (("a", "L4", "H90", 12), ("b", "L4", "H91", 5), ("c", "L3", "H90", 4),
            ("d", "L2", "H91", 2), ("e", "L1", "H91", 2))
CAP_LEVEL = {f"{prefix}{i}": lv for prefix, lv, _, n in CAP_PLAN for i in range(1, n + 1)}
CAP_FIRST_10 = ["a1", "a2", "b1", "c1", "c2", "c3", "d1", "d2", "e1", "e2"]


class _Cap:
    """A render fixture: people, companies, routing, verified rows."""

    def __init__(self):
        self.people, self.companies, self.rows = [], [], {}
        self.routing = {PERSON_CAMPAIGN_KEY: {}, PERSON_VARS_KEY: {}, PERSON_VARS_EXPIRE_KEY: {}}

    def add(self, person, cid, company=None, row=None, facts=None, expires=None):
        rid = person["id"]["record_id"]
        self.people.append(person)
        self.companies.append(company or _company(f"co-{rid}", name="Atrium Management Company"))
        self.routing[PERSON_CAMPAIGN_KEY][rid] = cid
        if row is not None:
            self.rows[rid] = row
        if facts is not None:
            self.routing[PERSON_VARS_KEY][rid] = facts
            self.routing[PERSON_VARS_EXPIRE_KEY][rid] = expires or FUTURE
        return self

    def new_drafts(self):
        """The 25 new per-lead candidates (CAP_PLAN), no Attio state."""
        for prefix, lv, hook, n in CAP_PLAN:
            for i in range(1, n + 1):
                rid = f"{prefix}{i}"
                self.add(_pl_person(rid, company=f"co-{rid}"), CAP_CIDS[lv],
                         row=_vrow(campaign_id=CAP_CIDS[lv], campaign_name=CAP_NAMES[lv],
                                   hook_id=hook, magnet_id="92"))
        return self

    def render(self, *, max_drafts=review.MAX_DRAFTS, module=None, dry_run=False):
        attio = _FakeAttio(self.people, self.companies, [], dry_run=dry_run)
        led = Ledger("ingest", REVIEW_REASONS, REVIEW_FLAGS)
        kw = {} if module is not None else {"max_drafts": max_drafts}
        result = (module or review).render(self.routing, attio, _Provider(CAP_CAMPAIGNS), led,
                                           now=NOW, email_vars=self.rows, batch=BATCH, **kw)
        return result, attio, led


def _by_rid(result, attio, led, rids) -> dict:
    """Everything a run did to these people: merges, render rows, flags, stops."""
    stage = _stage(led)
    return {rid: {"merges": [m for m in attio.merges if m[1] == rid],
                  "renders": [r for r in result["renders"] if r["record_id"] == rid],
                  "flags": [(f["reason"], f.get("detail")) for f in stage["flags"] if f["id"] == rid],
                  "stops": [(s["reason"], s.get("detail")) for s in stage["stopped"] if s["id"] == rid]}
            for rid in rids}


def _over_cap(led) -> list[str]:
    return [s["id"] for s in _stage(led)["stopped"] if s["reason"] == "review:over_cap"]


def test_cap_order_round_robins_levels_then_groups_then_plan() -> None:
    keys = [("L4", "A")] * 3 + [("L4", "B")] * 2 + [("L3", "C")] * 2 + [("", "X")] + [("L1", "E")]
    check("cap_order: L4, L3, L1, then a level-less pick; inside L4 pair A, pair B, A, ...",
          review.cap_order(keys), [0, 5, 8, 7, 3, 6, 1, 4, 2])
    check("cap_order: an empty list", review.cap_order([]), [])
    check("draft_level: the token wherever it sits",
          [review.draft_level(n) for n in (MAG_NAME, "podcast/L4/Owner/11-250/guest-invite",
                                          "content/advice", None)], ["L4", "L4", "", ""])


def test_cap_writes_10_of_25_new_drafts_round_robin_by_level() -> None:
    result, attio, led = _Cap().new_drafts().render()
    stage = _stage(led)
    check("cap: the first 10 by level, then pair, then plan order are written (plan order)",
          [m[1] for m in attio.merges], CAP_FIRST_10)
    check("cap: level spread of the 10 written",
          collections.Counter(CAP_LEVEL[m[1]] for m in attio.merges),
          collections.Counter({"L4": 3, "L3": 3, "L2": 2, "L1": 2}))
    check("cap: inside L4 both pairs get a draft before pair H90 gets a second",
          sorted(json.loads(m[2]["send_vars"])["_hook_id"] for m in attio.merges
                 if CAP_LEVEL[m[1]] == "L4"), ["H90", "H90", "H91"])
    check("cap: every written row is a full new draft",
          {(tuple(sorted(m[2])), m[2]["hook_status"]) for m in attio.merges},
          {(("hook_status", "review_email", "send_vars"), "draft")})
    held = [rid for rid in CAP_LEVEL if rid not in CAP_FIRST_10]
    check("cap: the other 15 stop review:over_cap", sorted(_over_cap(led)), sorted(held))
    check("cap: an over_cap stop says why",
          next((s["detail"] for s in stage["stopped"] if s["id"] == "a12"), None),
          "a12: past the 10-draft cap of this run")
    check("cap: held rows are not in renders (approve_drafts and dispatch see them as stale)",
          sorted(r["record_id"] for r in result["renders"]), sorted(CAP_FIRST_10))
    check("cap: counts", (result["written"], result["rendered"], result["drafts_written"],
                          result["drafts_held"], result["max_drafts"]), (10, 10, 10, 15, 10))
    check("cap: balanced, 25 arrive, 10 pass", (led.balanced(), stage["arrived"], stage["passed"]),
          (True, 25, 10))

    for n, want in ((1, ["a1"]), (4, ["a1", "c1", "d1", "e1"]),
                    (5, ["a1", "b1", "c1", "d1", "e1"])):
        _, attio, _ = _Cap().new_drafts().render(max_drafts=n)
        check(f"cap {n}: one per level first, then L4's second pair", [m[1] for m in attio.merges],
              want)

    result, attio, led = _Cap().new_drafts().render(dry_run=True)
    check("cap, dry: 10 would write, 15 held, nothing written",
          (result["would_write"], result["drafts_held"], attio.writes_skipped, attio.merges),
          (10, 15, 10, []))


def test_cap_zero_writes_every_new_draft() -> None:
    result, attio, led = _Cap().new_drafts().render(max_drafts=0)
    check("--max-drafts 0: all 25 written, none held",
          (len(attio.merges), result["drafts_written"], result["drafts_held"], _over_cap(led)),
          (25, 25, 0, []))
    result, attio, _ = _Cap().new_drafts().render(max_drafts=None)
    check("max_drafts=None is the default cap, never no cap", len(attio.merges), review.MAX_DRAFTS)
    check("MAX_DRAFTS is 10 (Luka 2026-10-28)", review.MAX_DRAFTS, 10)
    try:
        _Cap().new_drafts().render(max_drafts=-1)
        raised = False
    except ValueError:
        raised = True
    check("a negative cap raises", raised, True)


def _drafted_once(rid: str, **row_kw) -> dict:
    """A per-lead person as Attio holds them after one apply render of BATCH."""
    person = _pl_person(rid, company=f"co-{rid}")
    _, attio, _ = _Cap().add(person, "cid-mag", row=_vrow(**row_kw)).render()
    w = attio.merges[0][2]
    return _status(person, status=w["hook_status"], text=w["review_email"],
                   sv=json.loads(w["send_vars"]))


def _with_kept_rows(fx: _Cap) -> dict:
    """Rows the cap never counts or touches, FIRST in plan order and at L4,
    so a cap that counted them would admit them before any new draft.
    Returns {rid: the outcome origin/main gives it}."""
    appr = _status(_drafted_once("k-appr"), status="approved")
    fx.add(appr, "cid-mag", row=_vrow(email_1=EMAIL_1.replace("small", "tiny")))
    edit = _drafted_once("k-edit")
    _status(edit, text=edit["values"]["review_email"][0]["value"].replace(HOOK_LINE, "Edited by Luka."))
    fx.add(edit, "cid-mag", row=_vrow(email_1=EMAIL_1.replace("small", "tiny")))
    fx.add(_drafted_once("k-same"), "cid-mag", row=_vrow())
    co = _company("co-r-appr")
    r_appr = approve(_person("r-appr", "Mia", "Ruiz", "r-appr@x.example", company="co-r-appr",
                             hook=None), co, send_vars(expires="2026-10-07"))
    fx.add(r_appr, "cid-slow", company=co, facts={**LISTING, "listing_days": "76"},
           expires="2026-10-08")
    for rid, sv, expires in (("r-same", send_vars(), FUTURE),
                             ("r-fresh", send_vars(expires="2026-10-07"), "2026-10-08")):
        person = _status(_person(rid, "Mia", "Ruiz", f"{rid}@x.example", company=f"co-{rid}",
                                 hook=None), status="approved", text=SLOW_TEXT, sv=sv)
        fx.add(person, "cid-slow", company=_company(f"co-{rid}"), facts=LISTING, expires=expires)
    fx.add(_status(_person("h-same", "Eve", "Ng", "h-same@x.example", company="co-h-same",
                           hook="loved your episode", hook_status="draft"), text=HOOK_TEXT),
           "cid-hook")
    return {"k-appr": "approval_kept", "k-edit": "luka_edit_kept", "k-same": "unchanged",
            "r-appr": "approval_kept", "r-same": "unchanged", "r-fresh": "unchanged",
            "h-same": "unchanged"}


def test_cap_never_counts_or_touches_kept_rows() -> None:
    fx = _Cap()
    kept = _with_kept_rows(fx)
    result, attio, led = fx.new_drafts().render()
    check("kept rows: each passes with origin/main's outcome",
          {r["record_id"]: r["outcome"] for r in result["renders"] if r["record_id"] in kept}, kept)
    check("kept rows: none stopped (never review:over_cap)",
          [s for s in _stage(led)["stopped"] if s["id"] in kept], [])
    check("kept rows: nothing written but r-fresh's fresher send_vars (as on origin/main)",
          [m for m in attio.merges if m[1] in kept],
          [("people", "r-fresh", {"send_vars": json.dumps(send_vars(expires="2026-10-08"),
                                                          sort_keys=True)})])
    check("kept rows: uncounted, the 10 new drafts are still written",
          ([m[1] for m in attio.merges if m[1] not in kept], result["drafts_written"],
           result["drafts_held"]), (CAP_FIRST_10, 10, 15))
    check("kept rows: counts", (result["approval_kept"], result["luka_edit_kept"],
                                result["unchanged"], result["written"]), (2, 1, 4, 11))
    base = _base_review()
    if base is not None:
        fx_base = _Cap()
        _with_kept_rows(fx_base)
        b = _by_rid(*fx_base.new_drafts().render(module=base), kept)
        check(f"kept rows: merges, renders, flags and stops identical to review.py@{BASE_SHA}",
              _by_rid(result, attio, led, kept), b)


def _with_guard_rows(fx: _Cap) -> dict:
    """Hook-only picks FIRST in plan order at L4: the 2026-10-06 first
    render of an old verdict (approved / rejected, no review_email: reset to
    draft), and hook-only re-renders. Returns {rid: (writes, outcome)}, what
    origin/main does with each."""
    def eve(rid, status, text=None):
        person = _person(rid, "Eve", "Ng", f"{rid}@x.example", company=f"co-{rid}",
                         hook="loved your episode", hook_status=status)
        fx.add(_status(person, text=text), "cid-hook")
    eve("g-appr", "approved")
    eve("g-rej", "rejected")
    eve("h-stale", "draft", "an older hook text")
    eve("h-appr", "approved", "an older hook text")
    eve("h-none", None)
    reset = {"review_email": HOOK_TEXT, "hook_status": "draft"}
    text_only = {"review_email": HOOK_TEXT}
    return {"g-appr": (reset, "reset_to_draft"), "g-rej": (reset, "reset_to_draft"),
            "h-stale": (text_only, "rendered"), "h-appr": (text_only, "rendered"),
            "h-none": (text_only, "rendered")}


def test_cap_leaves_the_2026_10_06_hook_only_guard_as_on_origin_main() -> None:
    fx = _Cap()
    guard = _with_guard_rows(fx)
    result, attio, led = fx.new_drafts().render()
    got = _by_rid(result, attio, led, guard)
    check("guard: each hook-only row written exactly as origin/main writes it",
          {rid: ([m[2] for m in g["merges"]], [r["outcome"] for r in g["renders"]])
           for rid, g in got.items()},
          {rid: ([w], [o]) for rid, (w, o) in guard.items()})
    check("guard: the old approval / rejection is flagged reset_to_draft, first render",
          (got["g-appr"]["flags"], got["g-rej"]["flags"]),
          ([("review:reset_to_draft", "g-appr was approved, first render")],
           [("review:reset_to_draft", "g-rej was rejected, first render")]))
    check("guard: never stopped, never review:over_cap", [g["stops"] for g in got.values()],
          [[]] * len(guard))
    check("guard: uncounted, the 10 new drafts are still written",
          ([m[1] for m in attio.merges if m[1] not in guard], result["drafts_written"],
           result["drafts_held"]), (CAP_FIRST_10, 10, 15))
    base = _base_review()
    if base is not None:
        fx_base = _Cap()
        _with_guard_rows(fx_base)
        check(f"guard: merges, renders, flags and stops identical to review.py@{BASE_SHA}",
              got, _by_rid(*fx_base.new_drafts().render(module=base), guard))


def test_cap_counts_hook_only_first_renders_and_research_drafts_alike() -> None:
    """Every lane's new drafts share the one cap: hook-only FIRST renders at
    draft (podcast, L4), research drafts (slow listing, L4) and per-lead
    drafts (L3). 14 new: 10 written, 4 held, nothing written for those."""
    fx = _Cap()
    for i in range(1, 7):
        fx.add(_person(f"h{i}", "Eve", "Ng", f"h{i}@x.example", company=f"co-h{i}",
                       hook="loved your episode", hook_status="draft"), "cid-hook")
    for i in (1, 2):
        fx.add(_person(f"r{i}", "Mia", "Ruiz", f"r{i}@x.example", company=f"co-r{i}", hook=None,
                       hook_status=None), "cid-slow", company=_company(f"co-r{i}"), facts=LISTING)
    for i in range(1, 7):
        fx.add(_pl_person(f"c{i}", company=f"co-c{i}"), CAP_CIDS["L3"],
               row=_vrow(campaign_id=CAP_CIDS["L3"], campaign_name=CAP_NAMES["L3"],
                         hook_id="H90", magnet_id="92"))
    result, attio, led = fx.render()
    check("lanes: L4 hook-only and research round-robin with L3 per-lead; plan order written",
          [m[1] for m in attio.merges], ["h1", "h2", "h3", "r1", "r2", "c1", "c2", "c3", "c4", "c5"])
    check("lanes: a hook-only first render writes review_email only (status stays draft)",
          [m[2] for m in attio.merges if m[1] == "h1"], [{"review_email": HOOK_TEXT}])
    check("lanes: a research draft writes all three fields",
          [sorted(m[2]) for m in attio.merges if m[1] == "r1"],
          [["hook_status", "review_email", "send_vars"]])
    check("lanes: the rest stop review:over_cap, no review_email for approve_drafts to flip",
          (sorted(_over_cap(led)), sorted(r["record_id"] for r in result["renders"])),
          (["c6", "h4", "h5", "h6"], ["c1", "c2", "c3", "c4", "c5", "h1", "h2", "h3", "r1", "r2"]))
    check("lanes: balanced", led.balanced(), True)


def test_cap_is_per_run_a_rerun_writes_up_to_10_more() -> None:
    """No state across runs (documented): a re-run of the same batch finds
    the first run's drafts unchanged (uncounted) and writes up to 10 more."""
    fx = _Cap().new_drafts()
    people = {p["id"]["record_id"]: p for p in fx.people}
    _, attio, _ = fx.render()
    for _, rid, w in attio.merges:
        _status(people[rid], status=w["hook_status"], text=w["review_email"],
                sv=json.loads(w["send_vars"]))
    result, attio, led = fx.render()
    check("re-run: the first run's 10 come back unchanged, nothing written for them",
          (result["unchanged"], [m[1] for m in attio.merges if m[1] in CAP_FIRST_10]), (10, []))
    check("re-run: up to 10 more written, by level then pair",
          [m[1] for m in attio.merges],
          ["a3", "a4", "a5", "a6", "a7", "b2", "b3", "b4", "b5", "c4"])
    check("re-run: the last 5 held", sorted(_over_cap(led)), ["a10", "a11", "a12", "a8", "a9"])


def test_cap_cli_flag_and_line() -> None:
    import contextlib as _cl
    import io as _io
    import tempfile as _tf
    from .test_ingest import _attio_class, _swap

    class _SP:
        @staticmethod
        def get(**kw):
            return _Provider(CAP_CAMPAIGNS)
    fx = _Cap().new_drafts()
    with _tf.TemporaryDirectory() as d, isolated_runs():
        rpath = os.path.join(d, "routing.json")
        json.dump(fx.routing, open(rpath, "w"))
        vpath = os.path.join(d, "a-email1-verified.json")
        json.dump({"run_id": "a", "batch": BATCH, "people": fx.rows}, open(vpath, "w"))
        for extra, line, merges in (
                (["--apply"], "cap 10: 10 written, 15 held review:over_cap", 10),
                (["--apply", "--max-drafts", "3"], "cap 3: 3 written, 22 held review:over_cap", 3),
                (["--apply", "--max-drafts", "0"], "cap off: 25 written, 0 held review:over_cap", 25),
                ([], "cap 10: 10 would write, 15 held review:over_cap", 0)):
            attio = _FakeAttio(fx.people, fx.companies, [], dry_run="--apply" not in extra)
            out = _io.StringIO()
            with _swap(review, Attio=_attio_class(attio), sending_provider=_SP), \
                    _cl.redirect_stdout(out):
                code = review.main(["render", rpath, "--vars", vpath, *extra])
            check(f"CLI {extra}: exit 0, the cap line, {merges} merges",
                  (code, line in out.getvalue().splitlines(), len(attio.merges)), (0, True, merges))
        err = _io.StringIO()
        try:
            with _cl.redirect_stderr(err):
                review.main(["render", rpath, "--vars", vpath, "--max-drafts", "-1"])
            code = None
        except SystemExit as e:
            code = e.code
        check("CLI --max-drafts -1 is refused before anything runs", code, 2)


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
        test_cap_order_round_robins_levels_then_groups_then_plan,
        test_cap_writes_10_of_25_new_drafts_round_robin_by_level,
        test_cap_zero_writes_every_new_draft,
        test_cap_never_counts_or_touches_kept_rows,
        test_cap_leaves_the_2026_10_06_hook_only_guard_as_on_origin_main,
        test_cap_counts_hook_only_first_renders_and_research_drafts_alike,
        test_cap_is_per_run_a_rerun_writes_up_to_10_more,
        test_cap_cli_flag_and_line,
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
