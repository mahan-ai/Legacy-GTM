"""
One-off: separate "bad email address" from "this person opted out".

`do_not_contact` should mean exactly one thing — the person asked us to stop.
140 people carry it because their *email* bounced, which is a fact about an
address, not a wish expressed by a human. They also carry
`email_verification = Verified`, which is plainly false: the address bounced.

The distinction matters operationally, not just semantically:

  * A bounce should block the **email channel**, not the person. 150 of the 164
    blocked have LinkedIn URLs and are reachable on HeyReach today.
  * If a verifiable address turns up later, the person should become contactable
    again automatically. A `do_not_contact` flag would have to be cleared by
    hand, and nobody would ever know to do it.

**Deliberately not touched — 22 "Replied - negative" and 2 "Unsubscribed".**
Those are signals a human gave us. A negative reply is genuinely ambiguous —
some mean "not right now", some mean "remove me" — and the cost of being wrong
is contacting someone who asked us not to. They also stay suppressed by
`contact_status` regardless, so clearing the flag would change nothing except
lose information.

Run:  python3 -m tools.ingest.fix_blocked report | apply
"""
from __future__ import annotations

import json
import os
import sys

from .attio import Attio

PEOPLE = "people"
# Only this status is a bad address rather than a human decision.
FIXABLE_STATUS = "Bounced"
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "fix_blocked_log.json")


def blocked(attio: Attio) -> list[dict]:
    return [p for p in attio.query(PEOPLE) if Attio.value(p, "do_not_contact") is True]


def split(people: list[dict]) -> tuple[list[dict], list[dict]]:
    fix = [p for p in people if Attio.value(p, "contact_status") == FIXABLE_STATUS]
    keep = [p for p in people if Attio.value(p, "contact_status") != FIXABLE_STATUS]
    return fix, keep


def describe(attio: Attio) -> None:
    people = blocked(attio)
    fix, keep = split(people)
    reachable = sum(1 for p in fix if Attio.value(p, "linkedin"))
    print(f"do_not_contact = true            {len(people)}")
    print(f"  bounced — will be corrected    {len(fix)}")
    print(f"    of those, reachable on LinkedIn  {reachable}")
    print(f"  human signal — left alone      {len(keep)}")
    for p in keep[:5]:
        print(f"    {str(Attio.value(p,'name'))[:28]:<28} {Attio.value(p,'contact_status')}")
    print("\nwould write, per bounced person:")
    print("    do_not_contact      true  -> false")
    print("    email_verification  ?     -> Invalid")
    print("\nEffect: email stays blocked (Screen reads email_verification), "
          "LinkedIn opens up.")


def apply(attio: Attio) -> None:
    people = blocked(attio)
    fix, keep = split(people)
    print(f"correcting {len(fix)} bounced, leaving {len(keep)} human signals alone")

    # Written before the change so a bad run is reversible from disk, not memory.
    before = [{"id": Attio.record_id(p),
               "name": Attio.value(p, "name"),
               "do_not_contact": True,
               "email_verification": Attio.value(p, "email_verification"),
               "contact_status": Attio.value(p, "contact_status")} for p in fix]
    with open(LOG, "w") as f:
        json.dump(before, f, indent=1)
    print(f"previous values saved to {os.path.normpath(LOG)}")

    ok = fail = 0
    for i, person in enumerate(fix, 1):
        try:
            attio.merge(PEOPLE, Attio.record_id(person), {
                "do_not_contact": False,
                "email_verification": "Invalid",
            })
            ok += 1
        except Exception as e:
            fail += 1
            if fail <= 5:
                print(f"  FAIL {Attio.record_id(person)}: {e}")
        if i % 50 == 0:
            print(f"  {i}/{len(fix)}")
    print(f"done: {ok} corrected, {fail} failed")


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "report"
    attio = Attio(dry_run=cmd != "apply")
    if cmd == "apply":
        apply(attio)
    else:
        describe(attio)
    return 0


if __name__ == "__main__":
    sys.exit(main())
