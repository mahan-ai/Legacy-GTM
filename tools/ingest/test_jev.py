"""
Offline tests for the Jev client and its three injection seams.

No network. A fake `asker` returns a System One body; the real HTTP path
is not exercised here (that's `bench_jev` on live data).

    python3 -m tools.ingest.test_jev
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass

from . import jev
from .enrich import Classification, classify
from .llm import fill_tail

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _asker(choice_map: dict[str, str], noul_map: dict[str, float] | None = None,
           confidence: float = 0.9, skipped: str | None = None):
    def ask(state: str, questions: dict, **_kw):
        answers = {}
        for name, q in questions.items():
            kind = q.get("type")
            if kind == "choice":
                answers[name] = {
                    "type": "choice",
                    "choice": choice_map.get(name, "unknown"),
                    "confidence": confidence,
                    "probabilities": {choice_map.get(name, "unknown"): 1.0},
                }
            elif kind == "noul":
                answers[name] = {
                    "type": "noul",
                    "noul": (noul_map or {}).get(name, 0.9),
                }
        return jev.parse_response(
            {"model": "fake", "answers": answers,
             "usage": {"input_tokens": 10, "output_tokens": 0}},
            skipped=skipped,
        )
    return ask


def test_parse_and_abstain() -> None:
    resp = jev.parse_response({
        "model": "jev-latest",
        "answers": {
            "seniority": {
                "type": "choice", "choice": "C-suite",
                "confidence": 0.8, "probabilities": {"C-suite": 0.8},
            },
            "role_type": {
                "type": "choice", "choice": "unknown",
                "confidence": 0.9, "probabilities": {"unknown": 0.9},
            },
            "urgent": {"type": "noul", "noul": 0.2},
        },
        "usage": {"input_tokens": 100, "output_tokens": 4},
    }, seconds=0.12)
    check("model", resp.model, "jev-latest")
    check("picked seniority", resp.picked("seniority"), "C-suite")
    check("unknown is abstain", resp.picked("role_type"), None)
    check("low confidence abstains",
          jev.parse_response({"answers": {"x": {
              "type": "choice", "choice": "IC", "confidence": 0.2,
          }}}).picked("x"), None)
    check("noul no", resp.yes("urgent"), False)
    check("usd from input tokens", resp.usd, round(100 * 0.042 / 1_000_000, 8))
    check("schema-invalid option dropped",
          resp.picked("seniority", allow=("IC",)), None)


def test_classify_titles_fake() -> None:
    got = jev.classify_titles(
        ["Chief Storyteller", "VP of Leasing", ""],
        asker=_asker({"seniority": "C-suite", "role_type": "Other"}),
    )
    check("skips blank titles", "Chief Storyteller" in got, True)
    check("blank not sent", "" in got, False)
    check("seniority from jev", got["Chief Storyteller"].seniority, "C-suite")
    check("role from jev", got["Chief Storyteller"].role_type, "Other")
    check("from tag", got["Chief Storyteller"].seniority_from, "jev")
    # Attio would reject a made-up option; picked() drops it.
    bad = jev.classify_titles(
        ["Wizard"],
        asker=_asker({"seniority": "Archmage", "role_type": "Magic"}),
    )
    check("invalid option is a blank, not a write", bad, {})


def test_fill_tail_uses_classifier_seam() -> None:
    @dataclass
    class Row:
        job_title: str
        seniority: str | None = None
        role_type: str | None = None

    # Regex already knows "Owner" — fill_tail must not send it.
    rows = [
        Row("Owner", seniority="Owner/Founder", role_type="Executive / Owner"),
        Row("Chief Storyteller"),
    ]
    sent, filled = fill_tail(
        rows,
        classifier=lambda titles: {
            t: Classification(seniority="C-suite", role_type="Other",
                              seniority_from="jev", role_from="jev")
            for t in titles
        },
    )
    check("only the tail is sent", sent, 1)
    check("tail filled", filled, 1)
    check("regex row untouched", rows[0].seniority, "Owner/Founder")
    check("tail seniority", rows[1].seniority, "C-suite")
    check("tail role", rows[1].role_type, "Other")


def test_regex_not_replaced() -> None:
    # The whole point of wrapping rather than replacing: a title the table
    # answers is still the table's answer, even if Jev would disagree.
    table = classify("VP of Leasing")
    check("regex seniority", table.seniority, "VP/Director")
    check("regex role", table.role_type, "Leasing")
    check("regex complete so fill_tail will skip it", table.complete, True)


def test_identify_decide_fake() -> None:
    from ..research import identify as identify_mod
    hits = [
        {"url": "https://example.com/podcast", "title": "A show",
         "publishedDate": "2026-01-02T00:00:00Z", "text": "Pat is CEO of Acme."},
        {"url": "https://other.com/x", "title": "Someone else",
         "publishedDate": "2020-01-01", "text": "unrelated"},
    ]
    entry = {
        "person": {"name": "Pat", "title": "CEO", "company": "Acme Co",
                   "city": "Boston", "domain": "acme.com"},
        "status": "researched",
    }
    row = identify_mod.decide(
        "pat@acme.com", entry, hits,
        asker=_asker(
            {"identity": "confirmed", "artifact_kind": "podcast", "artifact_hit": "0"},
            {"company_matches": 0.95, "city_matches": 0.8, "title_matches": 0.7},
        ),
    )
    check("identity", row["identity"], "confirmed")
    check("kind", row["artifact"]["kind"], "podcast")
    check("url from chosen hit", row["artifact"]["url"], "https://example.com/podcast")
    check("published truncated", row["artifact"]["published"], "2026-01-02")
    check("jev does not invent theme", row["artifact"]["theme"], "")
    check("company_matches", row["company_matches"], True)

    unknown = identify_mod.decide(
        "pat@acme.com", entry, hits,
        asker=_asker({"identity": "unknown", "artifact_kind": "news", "artifact_hit": "0"}),
    )
    check("unknown identity forces kind none", unknown["artifact"]["kind"], "none")
    check("unknown identity drops url", unknown["artifact"]["url"], "")


def test_judge_decide_fake() -> None:
    from ..research import judge as judge_mod
    person = {
        "hook": "was listening to a show and your episode came up. would love to have you on my podcast.",
        "tier": "podcast", "angle": "listened",
        "artifact": {"theme": "a family firm"},
        "person": {"company": "Acme Co", "domain": "acme.com"},
    }
    findings = judge_mod.regex_judge(
        person["hook"], company="Acme Co", domain="acme.com", tier="podcast")
    # A clean hook: Jev may pass.
    row = judge_mod.decide(
        "pat@acme.com", person, findings,
        asker=_asker({"verdict": "pass"},
                     {"specific": 0.9, "voice": 0.9, "diverse": 0.9}),
    )
    check("clean hook can pass", row["verdict"], "pass")
    check("jev never writes a rewrite", row["hook"], "")

    dirty = dict(person)
    dirty["hook"] = "Saw your talk at Acme — that story stayed with me."
    dirty_findings = judge_mod.regex_judge(
        dirty["hook"], company="Acme Co", domain="acme.com", tier="podcast")
    check("regex actually flagged the dirty hook", bool(dirty_findings), True)
    forced = judge_mod.decide(
        "pat@acme.com", dirty, dirty_findings,
        asker=_asker({"verdict": "pass"},
                     {"specific": 0.99, "voice": 0.99, "diverse": 0.99}),
    )
    check("regex findings beat a Jev pass", forced["verdict"], "rewrite")
    check("reasons carry regex codes",
          "judge:em_dash" in forced["reasons"] or "judge:company_named" in forced["reasons"]
          or "judge:banned_tell" in forced["reasons"]
          or "judge:capitalised_opener" in forced["reasons"],
          True)


def test_finder_sample_skips_mock_domains() -> None:
    from .bench_jev import sample_finder
    path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "finder", "runs", "2026-09-15-cohort-people.csv",
    )
    rows = sample_finder(path, 20)
    check("cohort csv exists and yields rows", bool(rows), True)
    check("no .test domains", any(r["job_title"] and ".test" in r["record_id"] for r in rows), False)
    check("titles are real strings", all(r["job_title"] for r in rows), True)
    hundred = sample_finder(path, 100)
    check("cohort has at least 100 real titles", len(hundred) >= 100, True)


def test_min_n_pads_from_finder_dir() -> None:
    from .bench_jev import FINDER_RUNS_DIR, sample_finder_dir
    rows = sample_finder_dir(FINDER_RUNS_DIR, 100)
    check("finder dir pads to 100", len(rows) >= 100, True)
    check("padded titles unique", len({r["job_title"] for r in rows}), len(rows))
    check("no .test in padded sample",
          any(".test" in (r["record_id"] or "") for r in rows), False)


def test_available_without_key() -> None:
    old = os.environ.pop("TYPESAFE_API_KEY", None)
    try:
        check("no key means unavailable", jev.available(), False)
        check("classify_titles with no key returns {}",
              jev.classify_titles(["Chief Storyteller"]), {})
        skipped = jev.ask("state", {"x": jev.noul("yes?")})
        check("ask skip reason names the key",
              "TYPESAFE_API_KEY" in (skipped.skipped or ""), True)
    finally:
        if old is not None:
            os.environ["TYPESAFE_API_KEY"] = old


def test_scrub_redacts_key_from_skip_reasons() -> None:
    old = os.environ.get("TYPESAFE_API_KEY")
    fake = "apikey_TESTSECRET_DO_NOT_COMMIT"
    os.environ["TYPESAFE_API_KEY"] = fake
    try:
        check("scrub replaces the key",
              jev._scrub(f"http_401: {fake} is bad"),
              "http_401: [redacted] is bad")
        check("scrub is a no-op when the key is absent from the text",
              jev._scrub("http_401: nope"), "http_401: nope")
    finally:
        if old is None:
            os.environ.pop("TYPESAFE_API_KEY", None)
        else:
            os.environ["TYPESAFE_API_KEY"] = old


TESTS = (
    test_parse_and_abstain,
    test_classify_titles_fake,
    test_fill_tail_uses_classifier_seam,
    test_regex_not_replaced,
    test_identify_decide_fake,
    test_judge_decide_fake,
    test_finder_sample_skips_mock_domains,
    test_min_n_pads_from_finder_dir,
    test_available_without_key,
    test_scrub_redacts_key_from_skip_reasons,
)


def main() -> int:
    for fn in TESTS:
        try:
            fn()
        except Exception as e:  # noqa: BLE001 — same idiom as test_ingest
            FAILURES.append(f"{fn.__name__} raised {type(e).__name__}: {e}")
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all jev tests passed ({len(TESTS)} cases)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
