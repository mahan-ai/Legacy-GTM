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
from .test_ingest import _ICP, _FakeAttio, _FakeInstantly, _company, _person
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
          "the hook pick's first render resets its older approval to draft",
          attio.merges,
          [("people", "p1", {"send_vars": json.dumps(send_vars(), sort_keys=True),
                             "review_email": SLOW_TEXT, "hook_status": "draft"}),
           ("people", "p5", {"review_email": HOOK_TEXT, "hook_status": "draft"})])
    check("apply: written counted", result["written"], 2)
    check("send_vars carry the facts, the campaign row and the expiry",
          json.loads(attio.merges[0][2]["send_vars"]), send_vars())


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

    # Once its facts expire the approval no longer stands: re-render as draft.
    _, attio, led = _render([mia_approved(send_vars(expires="2026-10-06"))],
                            _routing(next_day, "2026-10-08"), dry_run=False)
    check("expired: rewritten as draft with the new facts",
          (attio.merges[0][2]["hook_status"], json.loads(attio.merges[0][2]["send_vars"])),
          ("draft", send_vars(next_day, expires="2026-10-08")))
    check("flagged reset_to_draft", _flags(led), ["review:reset_to_draft"])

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
    for expires, want in ((FUTURE, "221 Lime St"), (PAST, None)):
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
