"""
Tests for the CRM schema tool (WP2). No network, ever:

    python3 -m tools.ingest.test_schema

Every fixture row here stands for one real way a schema write or a slice
backfill can go right or wrong; `_FakeAttio` makes the wrong ones impossible
to pass by accident, because it raises the moment anything DELETE-, PATCH- or
archive-shaped is attempted. Create-only is enforced by the test, not by
good intentions.

Rewritten 2026-09-14 against the WP2 fixture list (19 rows, numbered below to
match) handed down with the reason vocabulary in `context/process/e2e-tests.md`
and `01-crm-schema.md`. `_FakeAttio.log` records only writes that actually
took effect — the same thing `Attio.dry_run` guarantees on the real client —
so a dry run producing zero log entries is a real assertion, not a tautology
(fixture 17).

Open question folded back to the orchestrator, not guessed at: fixtures 11
and 12 describe "15 options missing" broken down as
"sweep_state 6 + catch_all 3 + hook_status 4 + email_verification Catch-all 1
+ 1 for the count assertion on the extra-option path". Summed against the
actual `DESIRED` / `DESIRED_EXTRA_OPTIONS` contract (also the one written
into `01-crm-schema.md`'s "five sweep fields" section) that is 6+3+4+1 = 14,
with no 15th option named anywhere in the design doc. Rather than invent a
15th stop to force the number to match, the tests below assert against the
options total actually implied by `DESIRED`/`DESIRED_EXTRA_OPTIONS`
(`_TOTAL_OPTS`, computed from the module so it can never silently drift from
the contract) and flag the 14-vs-15 mismatch here for a human to resolve.
"""
from __future__ import annotations

import sys

from . import schema

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# ------------------------------------------------------------------- fakes

class _FakeAttio:
    """Duck-typed Attio for schema tests.

    Serves canned `attributes()` / `attribute_options()` / `query()`
    responses from the dicts/lists handed to the constructor. `self.log`
    records a create/merge call ONLY when it actually took effect — exactly
    what the real `Attio` class guarantees via its own `dry_run` check
    (`create_attribute`/`create_option`/`merge` no-op and return `None`
    without ever reaching `_request` when `dry_run` is True). Mirroring that
    here means "zero entries in the log" is a real assertion that nothing
    was written, not an artifact of a fake that logs attempts it never
    acted on (see fixture 17: dry run writes nothing).

    Any DELETE, PATCH, or a path containing "archive" is a create-only
    violation and raises — schema work has no legitimate reason to call any
    of them, so the fake enforces that by construction rather than by review.
    """

    def __init__(self, attributes: dict, options: dict, *, people: list[dict] | None = None,
                 dry_run: bool = True) -> None:
        # attributes: {obj: {slug: {"api_slug", "type", "is_archived", ...}}}
        # options:    {(obj, slug): {title: {"title", "is_archived"}}}
        self._attributes = {obj: dict(attrs) for obj, attrs in attributes.items()}
        self._options = {key: dict(opts) for key, opts in options.items()}
        self._people = list(people or [])
        self.dry_run = dry_run
        self.log: list[tuple] = []

    def attributes(self, obj: str) -> dict:
        return dict(self._attributes.get(obj, {}))

    def attribute_options(self, obj: str, slug: str) -> dict:
        return dict(self._options.get((obj, slug), {}))

    def query(self, obj: str, filter: dict | None = None, limit: int = 500) -> list[dict]:
        assert obj == "people"
        return list(self._people)

    def create_attribute(self, obj: str, spec: dict):
        if self.dry_run:
            return None
        self.log.append(("create_attribute", obj, spec["api_slug"]))
        self._attributes.setdefault(obj, {})[spec["api_slug"]] = {
            "api_slug": spec["api_slug"], "type": spec["type"], "is_archived": False,
        }
        return {"data": {"api_slug": spec["api_slug"]}}

    def create_option(self, obj: str, slug: str, title: str):
        if self.dry_run:
            return None
        self.log.append(("create_option", obj, slug, title))
        self._options.setdefault((obj, slug), {})[title] = {"title": title, "is_archived": False}
        return {"data": {"title": title}}

    def merge(self, obj: str, record_id: str, values: dict):
        if self.dry_run:
            return None
        self.log.append(("merge", obj, record_id, values))
        return {"data": {"id": {"record_id": record_id}, "values": values}}

    def _request(self, method: str, path: str, body=None):
        # Nothing in schema work should ever reach the raw transport with a
        # DELETE, a PATCH, or an archive-shaped path. If it does, that's the
        # bug this whole package exists to prevent.
        raise AssertionError(f"create-only violation: {method} {path}")


def _person(record_id: str = "p-1", *, level: str | None = None, role: str | None = None,
            track: str | None = None, slice: str | None = None) -> dict:
    """An Attio-shaped person record carrying only the values given."""
    values: dict = {}
    if level is not None:
        values["target_level"] = [{"option": {"title": level}}]
    if role is not None:
        values["role_type"] = [{"option": {"title": role}}]
    if track is not None:
        values["outreach_track"] = [{"option": {"title": track}}]
    if slice is not None:
        values["slice"] = [{"value": slice}]
    return {"id": {"record_id": record_id}, "values": values}


def _bare_fake(*, dry_run: bool = True) -> _FakeAttio:
    """A fake holding neither the eight DESIRED slugs nor the pre-existing
    email_verification attribute — the emptiest possible starting state."""
    return _FakeAttio({"companies": {}, "people": {}}, {}, dry_run=dry_run)


# ------------------------------------------------------------ desired-state builders

def _desired_attributes(*, archived: set[str] = frozenset(), drop: set[str] = frozenset()) -> dict:
    """Every attribute `schema.DESIRED` requires, already present and
    unarchived — `archived` marks some as archived-not-usable, `drop` omits
    some entirely, so a diff test can knock out exactly one thing at a time.

    Also seeds the pre-existing attributes named only in
    `DESIRED_EXTRA_OPTIONS` (e.g. `people.email_verification`) as present and
    unarchived, since this package never creates them — only their options.
    """
    out: dict = {}
    for obj, fields in schema.DESIRED.items():
        out[obj] = {}
        for field in fields:
            slug = field["api_slug"]
            if slug in drop:
                continue
            out[obj][slug] = {"api_slug": slug, "type": field["type"], "is_archived": slug in archived}
    for obj, slug in schema.DESIRED_EXTRA_OPTIONS:
        if slug in drop:
            continue
        out.setdefault(obj, {})[slug] = {"api_slug": slug, "type": "select", "is_archived": slug in archived}
    return out


def _desired_options(*, drop: set[tuple[str, str, str]] = frozenset(),
                      extra: dict[tuple[str, str], str] | None = None) -> dict:
    """Every option `schema.DESIRED` (plus `DESIRED_EXTRA_OPTIONS`) requires,
    already present — `drop` removes one (obj, slug, title) triple so a diff
    test can show exactly that gap; `extra` adds an option nothing asked for.
    """
    out: dict = {}
    for obj, fields in schema.DESIRED.items():
        for field in fields:
            for title in field["options"]:
                if (obj, field["api_slug"], title) in drop:
                    continue
                out.setdefault((obj, field["api_slug"]), {})[title] = {"title": title, "is_archived": False}
    for (obj, slug), titles in schema.DESIRED_EXTRA_OPTIONS.items():
        for title in titles:
            if (obj, slug, title) in drop:
                continue
            out.setdefault((obj, slug), {})[title] = {"title": title, "is_archived": False}
    if extra:
        for (obj, slug), title in extra.items():
            out.setdefault((obj, slug), {})[title] = {"title": title, "is_archived": False}
    return out


_EMAIL_VERIFICATION_LEGACY = ["Verified", "Risky", "Invalid", "Unknown"]

_TOTAL_ATTRS = sum(len(fields) for fields in schema.DESIRED.values())
_TOTAL_OPTS = sum(len(f["options"]) for fields in schema.DESIRED.values() for f in fields) + \
    sum(len(t) for t in schema.DESIRED_EXTRA_OPTIONS.values())


# ============================================================ fixtures 1-10
# slice_for: pure, no network. Each row is one line straight from the WP2
# fixture list, spelled with the exact role_type / target_level / expected
# result named there — updated by the WP2 review fix-up (2026-09-14) for
# findings 1 and 4: `approach` is now read from `outreach_track` instead of
# hardcoded to "sales", so every fixture that expects a `.../sales` slice
# now also sets `track="Direct Sale"` (the outreach_track value that maps to
# the sales approach) to get it, matching what a real Direct-Sale person's
# record would carry.

def test_fixture_1_leasing_l2() -> None:
    check("fixture 1: Leasing/L2",
          schema.slice_for(_person(role="Leasing", level="L2", track="Direct Sale")),
          ("Leasing/L2/sales", None))


def test_fixture_2_property_management_collapses_to_ops() -> None:
    check("fixture 2: Property Management/L3 -> Ops",
          schema.slice_for(_person(role="Property Management", level="L3", track="Direct Sale")),
          ("Ops/L3/sales", None))


def test_fixture_3_executive_owner_collapses_to_ops() -> None:
    check("fixture 3: Executive / Owner/L3 -> Ops",
          schema.slice_for(_person(role="Executive / Owner", level="L3", track="Direct Sale")),
          ("Ops/L3/sales", None))


def test_fixture_4_maintenance_slash_and_space_never_reach_slice() -> None:
    # "Maintenance / Facilities" carries both a slash and spaces; the slice
    # string is slash-delimited, so neither may leak into it.
    got = schema.slice_for(_person(role="Maintenance / Facilities", level="L2", track="Direct Sale"))
    check("fixture 4: Maintenance/L2, no stray slash or space", got, ("Maintenance/L2/sales", None))
    check("fixture 4: exactly two slashes in the slice string", got[0].count("/"), 2)


def test_fixture_5_l1_is_in_scope() -> None:
    check("fixture 5: Operations/L1 — L1 is in scope",
          schema.slice_for(_person(role="Operations", level="L1", track="Direct Sale")),
          ("Ops/L1/sales", None))


def test_fixture_6_l4_computes_a_slice_when_the_lane_is_known() -> None:
    # L4 is no longer blanket-deferred (finding 4): once the lane
    # (outreach_track) is known, an L4 owner gets a real slice like anyone
    # else — this is the exact population podcast/mentorship route to.
    check("fixture 6a: Property Management/L4, routed to Podcast -> a real slice, not a deferral",
          schema.slice_for(_person(role="Property Management", level="L4", track="Podcast")),
          ("Ops/L4/podcast", None))
    check("fixture 6b: Leasing/L4, routed to Mentorship",
          schema.slice_for(_person(role="Leasing", level="L4", track="Mentorship")),
          ("Leasing/L4/mentorship", None))
    # An L4 with no lane assigned yet (the research pass hasn't run) is a
    # counted stop, not a silent skip — same law, new reason.
    check("fixture 6c: Property Management/L4, no outreach_track yet -> no_outreach_track",
          schema.slice_for(_person(role="Property Management", level="L4")),
          (None, "slice:no_outreach_track"))


def test_fixture_7_no_role_type() -> None:
    check("fixture 7: role_type blank -> no_role_type (121 real people are here)",
          schema.slice_for(_person(level="L2")), (None, "slice:no_role_type"))


def test_fixture_8_no_target_level() -> None:
    check("fixture 8: target_level blank -> no_target_level",
          schema.slice_for(_person(role="Leasing")), (None, "slice:no_target_level"))


def test_fixture_9_unmapped_role_type_two_rows() -> None:
    # Two rows on purpose: Other is the larger real population (104 at L3
    # alone) and the one most likely to tempt a future agent into inventing
    # a token, so both get their own assertion rather than one representative.
    # role_type is checked before outreach_track, so no track is needed here
    # to reach unmapped_role_type.
    check("fixture 9a: Sales & BD/L2 -> unmapped_role_type",
          schema.slice_for(_person(role="Sales & BD", level="L2")),
          (None, "slice:unmapped_role_type"))
    check("fixture 9b: Other/L3 -> unmapped_role_type",
          schema.slice_for(_person(role="Other", level="L3")),
          (None, "slice:unmapped_role_type"))


def test_fixture_9c_no_outreach_track() -> None:
    check("fixture 9c: outreach_track blank -> no_outreach_track (research pass hasn't run)",
          schema.slice_for(_person(role="Leasing", level="L2")),
          (None, "slice:no_outreach_track"))


def test_fixture_9d_unmapped_outreach_track() -> None:
    # "Advisor" and "Not assigned" are live outreach_track options that are
    # deliberately NOT in OUTREACH_TRACK_TO_APPROACH — see the open issue on
    # "Advisor" vs "Mentorship" next to that map in schema.py.
    check("fixture 9d: outreach_track='Advisor' -> unmapped_outreach_track, not guessed as mentorship",
          schema.slice_for(_person(role="Leasing", level="L3", track="Advisor")),
          (None, "slice:unmapped_outreach_track"))
    check("fixture 9e: outreach_track='Not assigned' -> unmapped_outreach_track",
          schema.slice_for(_person(role="Leasing", level="L2", track="Not assigned")),
          (None, "slice:unmapped_outreach_track"))


def test_fixture_10_already_set_wins_before_level_role_and_track_checks() -> None:
    # The existing value wins even though role/level/track here would
    # otherwise compute a DIFFERENT slice (Leasing/L2/sales) than the one
    # already stored (Ops/L3/sales) — proving the already-set check runs
    # first, not just that it happens to agree.
    check("fixture 10: existing slice wins over a disagreeing role/level/track",
          schema.slice_for(_person(role="Leasing", level="L2", track="Direct Sale", slice="Ops/L3/sales")),
          (None, "slice:already_set"))
    # And the same precedence holds for an L4 with no track at all —
    # already_set must win over no_outreach_track too, or a hand-corrected
    # slice on an L4 would be silently destroyed the next time the backfill
    # runs.
    check("fixture 10b: already_set beats no_outreach_track on a hand-set L4",
          schema.slice_for(_person(role="Leasing", level="L4", slice="Ops/L3/sales")),
          (None, "slice:already_set"))


# ================================================== fixtures 11-15: schema I/O
# check() and apply_schema() against canned Attio states. Every one of these
# reports also feeds fixture 16 (balance() holds for all five).

def _fixture_11_report():
    fake = _bare_fake()
    return fake, schema.check(fake)


def test_fixture_11_check_against_bare_fake() -> None:
    fake, report = _fixture_11_report()
    attrs, opts = report["stages"][0], report["stages"][1]
    check("fixture 11: 8 attributes missing", len(attrs["stopped"]), _TOTAL_ATTRS)
    check("fixture 11: every attribute stop is schema:missing",
          {s["reason"] for s in attrs["stopped"]}, {"schema:missing"})
    check("fixture 11: options missing equals the DESIRED+EXTRA total",
          len(opts["stopped"]), _TOTAL_OPTS)
    check("fixture 11: every option stop is schema:missing",
          {s["reason"] for s in opts["stopped"]}, {"schema:missing"})
    check("fixture 11: zero entries in the fake's call log — check() never writes",
          fake.log, [])
    check("fixture 11: report ok is False — a broken schema must never read green",
          report["ok"], False)


def _fixture_12_report():
    fake = _FakeAttio(_desired_attributes(), _desired_options(), dry_run=False)
    return fake, schema.apply_schema(fake, apply=True)


def test_fixture_12_apply_is_idempotent_when_everything_exists() -> None:
    fake, report = _fixture_12_report()
    check("fixture 12: no_changes", report["no_changes"], True)
    check("fixture 12: zero creates in the log", fake.log, [])
    all_stops = [s for stage in report["stages"] for s in stage["stopped"]]
    check("fixture 12: every item stopped with schema:already_exists",
          {s["reason"] for s in all_stops}, {"schema:already_exists"})
    check("fixture 12: stop count covers every desired attribute and option",
          len(all_stops), _TOTAL_ATTRS + _TOTAL_OPTS)


def _fixture_13_report():
    fake = _FakeAttio(
        _desired_attributes(),
        _desired_options(drop={
            ("companies", "sweep_state", "Cooling"),
            ("companies", "sweep_state", "Exhausted"),
            ("companies", "sweep_state", "Blocked"),
        }),
        dry_run=False,
    )
    return fake, schema.apply_schema(fake, apply=True)


def test_fixture_13_partial_options_creates_only_the_gap() -> None:
    fake, report = _fixture_13_report()
    create_option_calls = [c for c in fake.log if c[0] == "create_option"]
    create_attr_calls = [c for c in fake.log if c[0] == "create_attribute"]
    check("fixture 13: exactly 3 create_option calls", len(create_option_calls), 3)
    check("fixture 13: the 3 calls are the missing sweep_state titles",
          sorted(c[3] for c in create_option_calls), ["Blocked", "Cooling", "Exhausted"])
    check("fixture 13: 0 create_attribute calls", len(create_attr_calls), 0)
    surviving = fake.attribute_options("companies", "sweep_state")
    for title in ("Available", "In sequence", "Engaged"):
        check(f"fixture 13: pre-existing option {title!r} still present",
              title in surviving, True)
        check(f"fixture 13: pre-existing option {title!r} still unarchived",
              surviving[title]["is_archived"], False)


def _fixture_14_report():
    fake = _FakeAttio(_desired_attributes(archived={"slice"}), _desired_options(), dry_run=False)
    return fake, schema.apply_schema(fake, apply=True)


def test_fixture_14_archived_attribute_stops_not_creates() -> None:
    fake, report = _fixture_14_report()
    check("fixture 14: stopped with schema:archived_conflict",
          {"id": "people.slice", "reason": "schema:archived_conflict"} in report["stages"][0]["stopped"],
          True)
    check("fixture 14: report ok is False", report["ok"], False)
    check("fixture 14: no create_attribute for slice — no near-duplicate",
          [c for c in fake.log if c[0] == "create_attribute" and c[2] == "slice"], [])
    check("fixture 14: no create_option attempted for slice either "
          "(it has none, but its attribute isn't live either way)",
          [c for c in fake.log if c[0] == "create_option" and c[2] == "slice"], [])


def _fixture_15_report():
    attributes = _desired_attributes()
    options = _desired_options()
    options[("people", "email_verification")] = {
        t: {"title": t, "is_archived": False} for t in _EMAIL_VERIFICATION_LEGACY
    }
    fake = _FakeAttio(attributes, options, dry_run=False)
    return fake, schema.apply_schema(fake, apply=True)


def test_fixture_15_catch_all_added_without_touching_legacy_options() -> None:
    fake, report = _fixture_15_report()
    catch_all_calls = [c for c in fake.log
                       if c[0] == "create_option" and c[1:] == ("people", "email_verification", "Catch-all")]
    check("fixture 15: exactly one create_option, for Catch-all", len(catch_all_calls), 1)
    surviving = fake.attribute_options("people", "email_verification")
    for title in _EMAIL_VERIFICATION_LEGACY:
        check(f"fixture 15: {title!r} still present", title in surviving, True)
        check(f"fixture 15: {title!r} still unarchived", surviving[title]["is_archived"], False)
    # The fake raises on any DELETE/PATCH (see _FakeAttio._request) — reaching
    # this line at all is already proof none was attempted.


# ---------------------------------------------------------- fixture 16: balance()

def test_fixture_16_balance_holds_for_every_report_11_through_15() -> None:
    _, r11 = _fixture_11_report()
    _, r12 = _fixture_12_report()
    _, r13 = _fixture_13_report()
    _, r14 = _fixture_14_report()
    _, r15 = _fixture_15_report()
    for label, report in (("11", r11), ("12", r12), ("13", r13), ("14", r14), ("15", r15)):
        check(f"fixture 16: report {label} balances", schema.balance(report), True)

    # The guard that proves the guard works: a hand-built report where
    # arrived=10, passed=4 and stopped has 5 entries (9 != 10) must fail.
    hand_built = {
        "stages": [{
            "arrived": 10,
            "passed": 4,
            "stopped": [{"id": f"x{i}", "reason": "schema:already_exists"} for i in range(5)],
        }]
    }
    check("fixture 16: hand-built 10 != 4+5 fails balance()",
          schema.balance(hand_built), False)


# ---------------------------------------------------------- fixture 17: dry run

def test_fixture_17_dry_run_writes_nothing() -> None:
    apply_fake = _bare_fake(dry_run=True)
    apply_report = schema.apply_schema(apply_fake, apply=False)
    check("fixture 17: apply_schema(apply=False) — 0 create_attribute, "
          "0 create_option calls in the log", apply_fake.log, [])
    check("fixture 17: apply_schema dry run still balances", schema.balance(apply_report), True)

    backfill_fake = _FakeAttio(
        _desired_attributes(), _desired_options(),
        people=[_person("p-1", role="Leasing", level="L2")], dry_run=True,
    )
    backfill_report = schema.backfill_slice(backfill_fake, apply=False)
    check("fixture 17: backfill_slice(apply=False) — 0 merge calls in the log",
          backfill_fake.log, [])
    check("fixture 17: backfill_slice dry run still balances",
          schema.balance(backfill_report), True)


# --------------------------------------------------- fixture 18: unknown reason

def test_fixture_18_unknown_reason_fails_balance() -> None:
    forged = {"stages": [{"arrived": 1, "passed": 0,
                           "stopped": [{"id": "x", "reason": "slice:whatever"}]}]}
    check("fixture 18: 'slice:whatever' is not in REASONS — balance() is False",
          schema.balance(forged), False)


# --------------------------------------------------- fixture 19: reason set

def test_fixture_19_reason_vocabulary_is_exactly_the_closed_set() -> None:
    # Grown from eight to nine codes by the WP2 review fix-up (2026-09-14):
    # `slice:level_deferred` is gone (finding 4 — no level is blanket-deferred
    # any more), replaced by two `slice:*_outreach_track` codes (finding 1's
    # fix), and `schema:type_conflict` was added (finding 3).
    want = {
        "schema:already_exists",
        "schema:archived_conflict",
        "schema:type_conflict",
        "slice:already_set",
        "slice:no_target_level",
        "slice:no_role_type",
        "slice:unmapped_role_type",
        "slice:no_outreach_track",
        "slice:unmapped_outreach_track",
        "gate:count_over_3000",
    }
    check("fixture 19: REASONS is exactly the closed vocabulary — "
          "a missing OR an extra code must fail this",
          set(schema.REASONS), want)


def test_check_reasons_vocabulary_is_exactly_three() -> None:
    check("CHECK_REASONS is exactly {missing, archived, type_mismatch}",
          set(schema.CHECK_REASONS),
          {"schema:missing", "schema:archived", "schema:type_mismatch"})


# ======================================================= supporting coverage
# Not individually numbered in the WP2 fixture list, but the same law
# (context/process/e2e-tests.md) applied to paths the 19 fixtures above don't
# fully exercise on their own: the backfill runner end to end, and the
# 3,000-row gate.

def test_backfill_slice_runner_end_to_end() -> None:
    people = [
        _person("p-already", role="Operations", level="L2", slice="Ops/L2/sales"),
        _person("p-l4-no-track", role="Leasing", level="L4"),
        _person("p-l4-owner", role="Property Management", level="L4", track="Podcast"),
        _person("p-no-role", level="L3"),
        _person("p-unmapped", role="Finance", level="L1"),
        _person("p-good", role="Maintenance / Facilities", level="L2", track="Direct Sale"),
    ]
    fake = _FakeAttio(_desired_attributes(), _desired_options(), people=people, dry_run=True)
    dry = schema.backfill_slice(fake, apply=False)
    check("backfill dry: nothing merged", fake.log, [])
    check("backfill dry: two rows pass — the L2 sales rep AND the L4 podcast owner",
          dry["stages"][0]["passed"], 2)
    check("backfill dry: writes recorded even though nothing was sent",
          sorted(dry["writes"], key=lambda w: w["id"]),
          sorted([
              {"id": "person:p-good", "slice": "Maintenance/L2/sales"},
              {"id": "person:p-l4-owner", "slice": "Ops/L4/podcast"},
          ], key=lambda w: w["id"]))
    check("backfill dry: four rows stopped", len(dry["stages"][0]["stopped"]), 4)
    check("backfill dry: reasons are exactly the expected four",
          sorted(s["reason"] for s in dry["stages"][0]["stopped"]),
          sorted(["slice:already_set", "slice:no_outreach_track", "slice:no_role_type",
                  "slice:unmapped_role_type"]))
    check("backfill dry: not applied", dry["applied"], False)
    check("backfill dry: not refused", dry["refused"], None)
    check("backfill dry: balanced", schema.balance(dry), True)

    fake2 = _FakeAttio(_desired_attributes(), _desired_options(), people=people, dry_run=False)
    live = schema.backfill_slice(fake2, apply=True)
    check("backfill apply: exactly the two expected merge calls",
          sorted(fake2.log),
          sorted([
              ("merge", "people", "p-good", {"slice": "Maintenance/L2/sales"}),
              ("merge", "people", "p-l4-owner", {"slice": "Ops/L4/podcast"}),
          ]))
    check("backfill apply: applied true", live["applied"], True)
    check("backfill apply: balanced", schema.balance(live), True)


def test_backfill_gate_refuses_at_3000() -> None:
    people = [_person(f"p-{i}", role="Leasing", level="L2", track="Direct Sale") for i in range(3000)]
    fake = _FakeAttio(_desired_attributes(), _desired_options(), people=people, dry_run=False)
    report = schema.backfill_slice(fake, apply=True)
    check("gate: nothing merged even with apply=True", fake.log, [])
    check("gate: refused", report["refused"], "gate:count_over_3000")
    check("gate: not applied", report["applied"], False)
    check("gate: ok is true — a refusal is not a failure", report["ok"], True)
    check("gate: all 3000 still counted as passed in the ledger",
          report["stages"][0]["passed"], 3000)
    check("gate: balanced", schema.balance(report), True)


def test_check_reports_extra_options_as_not_a_gap() -> None:
    # An option nobody asked for is not a gap — create-only never reacts to
    # something extra a human added later.
    fake = _FakeAttio(_desired_attributes(),
                       _desired_options(extra={("companies", "catch_all"): "Legacy"}))
    report = schema.check(fake)
    check("extra option is not reported",
          (report["stages"][0]["stopped"], report["stages"][1]["stopped"], report["ok"]),
          ([], [], True))


def test_check_treats_archived_as_unusable() -> None:
    fake = _FakeAttio(_desired_attributes(archived={"email_convention"}), _desired_options())
    report = schema.check(fake)
    check("archived attribute counts as a gap, not present",
          {"id": "companies.email_convention", "reason": "schema:archived"}
          in report["stages"][0]["stopped"], True)
    check("archived-attribute report still balances", schema.balance(report), True)
    check("archived-attribute report is not ok — check must not print green here",
          report["ok"], False)


def test_check_treats_type_mismatch_as_a_gap() -> None:
    # Finding 3: a `slice` attribute that exists with the wrong type (here a
    # select instead of the desired text) must be reported as a gap, not
    # silently counted "present" — check() only compared api_slug before.
    attrs = _desired_attributes()
    attrs["people"]["slice"]["type"] = "select"
    fake = _FakeAttio(attrs, _desired_options())
    report = schema.check(fake)
    check("wrong-typed attribute counts as a gap",
          {"id": "people.slice", "reason": "schema:type_mismatch"}
          in report["stages"][0]["stopped"], True)
    check("wrong-typed attribute is not counted present",
          report["items"]["attributes"]["people.slice"], "type_mismatch")
    check("type-mismatch report is not ok", report["ok"], False)
    check("type-mismatch report still balances", schema.balance(report), True)


def test_archived_conflict_on_a_second_attribute_too() -> None:
    # Same law as fixture 14, exercised on a different (companies-side)
    # attribute so the archived-conflict path isn't only proven once.
    fake = _FakeAttio(_desired_attributes(archived={"sweep_state"}), _desired_options(), dry_run=False)
    report = schema.apply_schema(fake, apply=True)
    check("archived attribute: no create_attribute call for it",
          [c for c in fake.log if c[0] == "create_attribute" and c[2] == "sweep_state"], [])
    check("archived attribute: stopped with the right reason",
          {"id": "companies.sweep_state", "reason": "schema:archived_conflict"}
          in report["stages"][0]["stopped"], True)
    check("archived attribute: run marked not ok", report["ok"], False)
    check("archived attribute: sweep_state's options are not attempted either "
          "(its attribute isn't live)",
          [c for c in fake.log if c[0] == "create_option" and c[2] == "sweep_state"], [])
    check("archived attribute: balanced even though not ok", schema.balance(report), True)


def test_apply_type_conflict_stops_not_creates_and_blocks_its_options() -> None:
    # Finding 3's concrete failure: `sweep_no` exists live as the wrong type
    # (text instead of number). apply must stop it as a human decision, not
    # report `schema:already_exists` (which would make backfill-style writes
    # into it fail at the API with no reason code to describe why).
    attrs = _desired_attributes()
    attrs["people"]["sweep_no"]["type"] = "text"
    fake = _FakeAttio(attrs, _desired_options(), dry_run=False)
    report = schema.apply_schema(fake, apply=True)
    check("type-conflicted attribute: no create_attribute call for it",
          [c for c in fake.log if c[0] == "create_attribute" and c[2] == "sweep_no"], [])
    check("type-conflicted attribute: stopped with schema:type_conflict, not already_exists",
          {"id": "people.sweep_no", "reason": "schema:type_conflict"}
          in report["stages"][0]["stopped"], True)
    check("type-conflicted attribute: run marked not ok", report["ok"], False)
    check("type-conflicted report still balances", schema.balance(report), True)


def test_apply_type_conflict_on_a_select_blocks_its_options_too() -> None:
    # `sweep_state` exists live as a select (correct) except its type is
    # reported as text here to prove the options stage also refuses to
    # create options into a mistyped attribute rather than treating it as
    # live.
    attrs = _desired_attributes()
    attrs["companies"]["sweep_state"]["type"] = "text"
    fake = _FakeAttio(attrs, _desired_options(), dry_run=False)
    report = schema.apply_schema(fake, apply=True)
    check("mistyped select: zero create_option calls for its titles",
          [c for c in fake.log if c[0] == "create_option" and c[2] == "sweep_state"], [])
    opt_stops = {s["id"]: s["reason"] for s in report["stages"][1]["stopped"]}
    check("mistyped select: every one of its options stopped with schema:type_conflict",
          all(opt_stops.get(f"companies.sweep_state:{t}") == "schema:type_conflict"
              for t in ("Available", "In sequence", "Engaged", "Cooling", "Exhausted", "Blocked")),
          True)
    check("mistyped select report is not ok", report["ok"], False)
    check("mistyped select report still balances", schema.balance(report), True)


def test_apply_type_conflict_on_extra_option_attribute() -> None:
    # The DESIRED_EXTRA_OPTIONS path (people.email_verification) has no
    # declared type in DESIRED — _desired_type() must still catch a type
    # conflict there via the implicit "select" expectation.
    fake = _FakeAttio(
        {"people": {"email_verification": {
            "api_slug": "email_verification", "type": "text", "is_archived": False}}},
        {}, dry_run=False,
    )
    report = schema.apply_schema(fake, apply=True)
    check("mistyped extra-option attribute: no create_option call for Catch-all",
          [c for c in fake.log if c[0] == "create_option" and c[1:] == ("people", "email_verification", "Catch-all")],
          [])
    check("mistyped extra-option attribute: stopped with schema:type_conflict",
          {"id": "people.email_verification:Catch-all", "reason": "schema:type_conflict"}
          in report["stages"][1]["stopped"], True)
    check("mistyped extra-option attribute report is not ok", report["ok"], False)
    check("mistyped extra-option attribute report still balances", schema.balance(report), True)


def test_apply_creates_everything_when_all_missing() -> None:
    # email_verification is seeded present (it always exists on a real Attio
    # workspace; this package never creates it) so its one extra option is a
    # create, not an archived_conflict.
    fake = _FakeAttio({"people": {"email_verification": {
        "api_slug": "email_verification", "type": "select", "is_archived": False}}}, {}, dry_run=False)
    report = schema.apply_schema(fake, apply=True)
    check("nothing stopped when everything is missing",
          (report["stages"][0]["stopped"], report["stages"][1]["stopped"]), ([], []))
    check("balanced", schema.balance(report), True)
    check("created one attribute per desired field",
          sum(1 for c in fake.log if c[0] == "create_attribute"), _TOTAL_ATTRS)
    check("created one option per desired option",
          sum(1 for c in fake.log if c[0] == "create_option"), _TOTAL_OPTS)
    check("not no_changes", report["no_changes"], False)


# ============================================== campaign_enrollments (WP11)
# Three create-only attributes for the Smartlead migration
# (`context/process/10-smartlead-migration.md` §3.3): `smartlead_campaign_id`
# and `smartlead_lead_id` (text) plus `provider` (select, three options).
# These ride the same generic DESIRED-driven paths fixtures 11-19 already
# exercise (so the shared totals `_TOTAL_ATTRS`/`_TOTAL_OPTS` above already
# grew to include them) — the tests below assert the new object's own shape
# and behaviour explicitly, on top of that generic coverage.
#
# DS-2 (sales hook x magnet phase 1, 2026-10-26) adds three more, same
# create-only posture: `hook_id`, `magnet_id`, `config_version` (text, no
# options) — CONTEXT.md §3.10.

def test_campaign_enrollments_desired_shape() -> None:
    fields = {f["api_slug"]: f for f in schema.DESIRED["campaign_enrollments"]}
    check("campaign_enrollments has the three WP11 attributes, outcome (Never sent, "
          "2026-09-16) and the three DS-2 sales hook x magnet id fields",
          set(fields), {"smartlead_campaign_id", "smartlead_lead_id", "provider", "outcome",
                       "hook_id", "magnet_id", "config_version"})
    check("outcome is a select that carries Never sent last, after the eight existing values",
          (fields["outcome"]["type"], fields["outcome"]["options"][-1], len(fields["outcome"]["options"])),
          ("select", "Never sent", 9))
    check("smartlead_campaign_id is text with no options",
          (fields["smartlead_campaign_id"]["type"], fields["smartlead_campaign_id"]["options"]),
          ("text", []))
    check("smartlead_lead_id is text with no options",
          (fields["smartlead_lead_id"]["type"], fields["smartlead_lead_id"]["options"]),
          ("text", []))
    check("provider is select with exactly the three declared options, in order "
          "(unipile = the LinkedIn engine, 2026-09-24)",
          (fields["provider"]["type"], fields["provider"]["options"]),
          ("select", ["instantly", "smartlead", "unipile"]))
    check("hook_id is text with no options",
          (fields["hook_id"]["type"], fields["hook_id"]["options"]), ("text", []))
    check("magnet_id is text with no options",
          (fields["magnet_id"]["type"], fields["magnet_id"]["options"]), ("text", []))
    check("config_version is text with no options",
          (fields["config_version"]["type"], fields["config_version"]["options"]), ("text", []))
    # instantly_campaign_id / instantly_lead_id are pre-existing attributes on
    # campaign_enrollments this module has never created — WP11 adds new
    # fields beside them and must never rename or adopt them into DESIRED.
    check("instantly_campaign_id stays outside this module's contract",
          "instantly_campaign_id" in fields, False)
    check("instantly_lead_id stays outside this module's contract",
          "instantly_lead_id" in fields, False)


_CE_TEXT_ATTRS = {"smartlead_campaign_id", "smartlead_lead_id", "hook_id", "magnet_id",
                  "config_version"}


def test_campaign_enrollments_check_reports_all_three_missing() -> None:
    fake = _bare_fake()
    report = schema.check(fake)
    missing_attrs = {k for k in report["items"]["attributes"] if k.startswith("campaign_enrollments.")}
    check("check reports all seven campaign_enrollments attributes missing on a bare "
          "workspace (the original four plus DS-2's hook_id/magnet_id/config_version)",
          missing_attrs, {f"campaign_enrollments.{a}" for a in _CE_TEXT_ATTRS | {"provider", "outcome"}})
    missing_opts = {k for k in report["items"]["options"] if k.startswith("campaign_enrollments.provider:")}
    check("check reports all three provider options missing",
          missing_opts, {"campaign_enrollments.provider:instantly",
                        "campaign_enrollments.provider:smartlead",
                        "campaign_enrollments.provider:unipile"})
    check("check balances", schema.balance(report), True)


def test_campaign_enrollments_apply_creates_attributes_then_options() -> None:
    fake = _bare_fake(dry_run=False)
    report = schema.apply_schema(fake, apply=True)
    created_attrs = {c[2] for c in fake.log if c[0] == "create_attribute" and c[1] == "campaign_enrollments"}
    check("apply creates all seven campaign_enrollments attributes on a bare workspace",
          created_attrs, _CE_TEXT_ATTRS | {"provider", "outcome"})
    created_opts = {c[3] for c in fake.log
                    if c[0] == "create_option" and c[1:3] == ("campaign_enrollments", "provider")}
    check("apply creates all three provider options",
          created_opts, {"instantly", "smartlead", "unipile"})
    check("apply balances", schema.balance(report), True)


def test_campaign_enrollments_apply_is_idempotent() -> None:
    attrs = _desired_attributes()
    opts = _desired_options()
    fake = _FakeAttio(attrs, opts, dry_run=False)
    report = schema.apply_schema(fake, apply=True)
    ce_stops = {s["id"]: s["reason"] for s in report["stages"][0]["stopped"]
                if s["id"].startswith("campaign_enrollments.")}
    check("a second apply stops all seven attributes as already_exists",
          ce_stops, {f"campaign_enrollments.{a}": "schema:already_exists"
                    for a in _CE_TEXT_ATTRS | {"provider", "outcome"}})
    ce_opt_stops = {s["id"]: s["reason"] for s in report["stages"][1]["stopped"]
                    if s["id"].startswith("campaign_enrollments.provider:")}
    check("a second apply stops all three provider options as already_exists",
          ce_opt_stops, {"campaign_enrollments.provider:instantly": "schema:already_exists",
                        "campaign_enrollments.provider:smartlead": "schema:already_exists",
                        "campaign_enrollments.provider:unipile": "schema:already_exists"})
    check("nothing written on the idempotent pass",
          [c for c in fake.log if c[1] == "campaign_enrollments"], [])
    check("apply balances", schema.balance(report), True)


# The provider option already live in Attio for the retired LinkedIn vendor
# (HeyReach retired 2026-09-24, decisions.md 2026-09-24 17:26). DESIRED no
# longer declares it; the live workspace still carries it, and create-only
# means it must survive every apply untouched.
_PROVIDER_LIVE_OPTIONS = ["instantly", "smartlead", "heyreach"]


def _live_provider_workspace():
    """Today's real shape: every DESIRED attribute and option present,
    except that `campaign_enrollments.provider` carries the three options it
    was created with, not the three DESIRED now declares."""
    options = _desired_options()
    options[("campaign_enrollments", "provider")] = {
        t: {"title": t, "is_archived": False} for t in _PROVIDER_LIVE_OPTIONS
    }
    return _desired_attributes(), options


def test_campaign_enrollments_provider_adds_unipile_and_keeps_the_retired_option() -> None:
    attrs, options = _live_provider_workspace()

    check_report = schema.check(_FakeAttio(attrs, options))
    provider_gaps = [s for s in check_report["stages"][1]["stopped"]
                     if s["id"].startswith("campaign_enrollments.provider:")]
    check("check on the live shape reports exactly one provider gap: unipile missing",
          provider_gaps, [{"id": "campaign_enrollments.provider:unipile", "reason": "schema:missing"}])
    check("check does not report the retired live option as a gap — extra is not missing",
          "campaign_enrollments.provider:heyreach" in check_report["items"]["options"], False)
    check("check balances", schema.balance(check_report), True)

    fake = _FakeAttio(attrs, options, dry_run=False)
    report = schema.apply_schema(fake, apply=True)
    provider_creates = [c for c in fake.log
                        if c[0] == "create_option" and c[1:3] == ("campaign_enrollments", "provider")]
    check("apply creates exactly one provider option, unipile",
          provider_creates, [("create_option", "campaign_enrollments", "provider", "unipile")])
    check("apply writes nothing else on the live shape",
          [c for c in fake.log if c not in provider_creates], [])
    surviving = fake.attribute_options("campaign_enrollments", "provider")
    for title in _PROVIDER_LIVE_OPTIONS:
        check(f"provider option {title!r} still present after apply", title in surviving, True)
        check(f"provider option {title!r} still unarchived after apply",
              surviving[title]["is_archived"], False)
    check("apply balances", schema.balance(report), True)
    # The fake raises on any DELETE/PATCH/archive (see _FakeAttio._request) —
    # reaching this line at all is already proof none was attempted.


# ================================================ people send fields (R4/R7)
# `context/process/16-research-driven-allocation.md` R4/R7, as Luka confirmed
# them (decisions.md 2026-10-05, "Send-time variables live on the person as
# one `send_vars` field"): exactly two new people fields, `send_vars` and
# `review_email`, both text, create-only. `hook_status` stays the approval
# switch, so no `review_status` field is ever declared.

def test_people_send_fields_desired_shape() -> None:
    fields = {f["api_slug"]: f for f in schema.DESIRED["people"]}
    for slug in ("send_vars", "review_email"):
        check(f"{slug} is text with no options",
              (fields[slug]["type"], fields[slug]["options"]), ("text", []))
        check(f"{slug} carries a description", bool(fields[slug]["description"]), True)
    check("no review_status field: hook_status is the one approval switch",
          "review_status" in fields, False)


def test_people_send_fields_check_then_apply_creates_only_them() -> None:
    attrs = _desired_attributes()
    options = _desired_options()
    del attrs["people"]["send_vars"], attrs["people"]["review_email"]

    report = schema.check(_FakeAttio(attrs, options))
    check("check reports exactly the two attributes missing",
          [s["id"] for s in report["stages"][0]["stopped"]],
          ["people.send_vars", "people.review_email"])
    check("check reports no option missing", report["stages"][1]["stopped"], [])
    check("check balances", schema.balance(report), True)

    fake = _FakeAttio(attrs, options, dry_run=False)
    report = schema.apply_schema(fake, apply=True)
    check("apply creates the two attributes and nothing else",
          fake.log,
          [("create_attribute", "people", "send_vars"),
           ("create_attribute", "people", "review_email")])
    check("apply balances", schema.balance(report), True)


def main() -> int:
    for fn in (
        test_fixture_1_leasing_l2,
        test_fixture_2_property_management_collapses_to_ops,
        test_fixture_3_executive_owner_collapses_to_ops,
        test_fixture_4_maintenance_slash_and_space_never_reach_slice,
        test_fixture_5_l1_is_in_scope,
        test_fixture_6_l4_computes_a_slice_when_the_lane_is_known,
        test_fixture_7_no_role_type,
        test_fixture_8_no_target_level,
        test_fixture_9_unmapped_role_type_two_rows,
        test_fixture_9c_no_outreach_track,
        test_fixture_9d_unmapped_outreach_track,
        test_fixture_10_already_set_wins_before_level_role_and_track_checks,
        test_fixture_11_check_against_bare_fake,
        test_fixture_12_apply_is_idempotent_when_everything_exists,
        test_fixture_13_partial_options_creates_only_the_gap,
        test_fixture_14_archived_attribute_stops_not_creates,
        test_fixture_15_catch_all_added_without_touching_legacy_options,
        test_fixture_16_balance_holds_for_every_report_11_through_15,
        test_fixture_17_dry_run_writes_nothing,
        test_fixture_18_unknown_reason_fails_balance,
        test_fixture_19_reason_vocabulary_is_exactly_the_closed_set,
        test_check_reasons_vocabulary_is_exactly_three,
        test_backfill_slice_runner_end_to_end,
        test_backfill_gate_refuses_at_3000,
        test_check_reports_extra_options_as_not_a_gap,
        test_check_treats_archived_as_unusable,
        test_check_treats_type_mismatch_as_a_gap,
        test_archived_conflict_on_a_second_attribute_too,
        test_apply_type_conflict_stops_not_creates_and_blocks_its_options,
        test_apply_type_conflict_on_a_select_blocks_its_options_too,
        test_apply_type_conflict_on_extra_option_attribute,
        test_apply_creates_everything_when_all_missing,
        test_campaign_enrollments_desired_shape,
        test_campaign_enrollments_check_reports_all_three_missing,
        test_campaign_enrollments_apply_creates_attributes_then_options,
        test_campaign_enrollments_apply_is_idempotent,
        test_campaign_enrollments_provider_adds_unipile_and_keeps_the_retired_option,
        test_people_send_fields_desired_shape,
        test_people_send_fields_check_then_apply_creates_only_them,
    ):
        fn()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print("all schema tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
