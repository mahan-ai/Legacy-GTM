"""
TypeSafe Jev — typed decisions for the leftover English.

Jev is a System One model: unstructured state in, Choice / Score / Noul
out. It does not generate text. That is the whole point of putting it
here rather than swapping another chat model into `llm.py`.

This module is the only place that talks to `api.typesafe.ai`. Callers
get typed answers or a blank; they never parse a string. Same contract
as `llm.py`: optional by construction. No `TYPESAFE_API_KEY`, no
network, a 4xx, a malformed body — every one of them comes back as "no
answer", and the row stays unclassified / unjudged for review.

The lookup tables in `enrich.py` and the regex layer in `judge.py` are
not replaced. Jev answers the tail those tables leave, and only that.

    python3 -m tools.ingest.bench_jev   # live comparison on real Attio /
                                        # finder / research data
    # write-up + row CSVs: context/experiments/jev/
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from .enrich import ROLE_TYPE, SENIORITY, Classification

ENDPOINT = "https://api.typesafe.ai/v1/systemone"
DEFAULT_MODEL = "jev-latest"
# First-party price, 2026-09-15 launch. Output is unmetered.
INPUT_USD_PER_MTOK = 0.042
# TypeSafe's documented "genuinely unsure" floor. Below this we abstain
# rather than write a guess Attio would then route on.
ABSTAIN_CONFIDENCE = 0.5
UNKNOWN = "unknown"


class JevError(RuntimeError):
    pass


@dataclass
class Answer:
    name: str
    type: str
    value: Any = None
    confidence: float | None = None
    probabilities: dict | None = None
    raw: dict = field(default_factory=dict)


@dataclass
class Response:
    model: str
    answers: dict[str, Answer]
    usage: dict
    seconds: float = 0.0
    skipped: str | None = None

    @property
    def input_tokens(self) -> int:
        return int(self.usage.get("input_tokens") or 0)

    @property
    def usd(self) -> float:
        return round(self.input_tokens * INPUT_USD_PER_MTOK / 1_000_000, 8)

    def choice(self, name: str) -> str | None:
        ans = self.answers.get(name)
        return ans.value if ans and ans.type == "choice" else None

    def noul(self, name: str) -> float | None:
        ans = self.answers.get(name)
        if ans and ans.type == "noul" and isinstance(ans.value, (int, float)):
            return float(ans.value)
        return None

    def picked(self, name: str, *, min_confidence: float = ABSTAIN_CONFIDENCE,
               allow: tuple[str, ...] | None = None) -> str | None:
        """Choice with the abstain rule applied. `unknown` / low confidence
        / a value not in `allow` all come back as None — never a guess."""
        ans = self.answers.get(name)
        if not ans or ans.type != "choice":
            return None
        value = ans.value
        if not isinstance(value, str) or value == UNKNOWN:
            return None
        if ans.confidence is not None and ans.confidence < min_confidence:
            return None
        if allow is not None and value not in allow:
            return None
        return value

    def yes(self, name: str, *, threshold: float = 0.5) -> bool | None:
        p = self.noul(name)
        if p is None:
            return None
        return p >= threshold


def available() -> bool:
    return bool(os.environ.get("TYPESAFE_API_KEY"))


def model_name() -> str:
    return os.environ.get("TYPESAFE_MODEL") or DEFAULT_MODEL


def choice(instructions: str, criteria: dict[str, str]) -> dict:
    return {"type": "choice", "instructions": instructions, "criteria": criteria}


def noul(instructions: str) -> dict:
    return {"type": "noul", "instructions": instructions}


def score(instructions: str, criteria: list[str]) -> dict:
    return {"type": "score", "instructions": instructions, "criteria": criteria}


def parse_response(payload: dict, *, seconds: float = 0.0,
                   skipped: str | None = None) -> Response:
    """Turn a System One JSON body (or a test double of one) into Answers.
    Unknown question types are kept, not dropped — a new primitive should
    show up as a blank value, not a KeyError."""
    raw_answers = payload.get("answers") or {}
    answers: dict[str, Answer] = {}
    if isinstance(raw_answers, dict):
        for name, body in raw_answers.items():
            if not isinstance(body, dict):
                continue
            kind = body.get("type") or ""
            if kind == "choice":
                value = body.get("choice")
            elif kind == "noul":
                value = body.get("noul")
            elif kind == "score":
                value = body.get("score")
            else:
                value = None
            conf = body.get("confidence")
            answers[name] = Answer(
                name=name, type=kind, value=value,
                confidence=float(conf) if isinstance(conf, (int, float)) else None,
                probabilities=body.get("probabilities")
                if isinstance(body.get("probabilities"), dict) else None,
                raw=body,
            )
    usage = payload.get("usage") or {}
    if not isinstance(usage, dict):
        usage = {}
    return Response(
        model=str(payload.get("model") or model_name()),
        answers=answers, usage=usage, seconds=seconds, skipped=skipped,
    )


def _scrub(text: str) -> str:
    """Never let the API key leak into a skip reason or a run report."""
    key = os.environ.get("TYPESAFE_API_KEY") or ""
    if key:
        text = text.replace(key, "[redacted]")
    return text


def ask(state: str, questions: dict[str, dict], *, timeout: int = 60) -> Response:
    """One System One call. Empty questions or a missing key skip the
    network the same way `llm.classify_titles` does."""
    if not questions:
        return parse_response({}, skipped="no_questions")
    if not available():
        return parse_response({}, skipped="no_api_key: TYPESAFE_API_KEY not set")

    payload = {"state": state, "model": model_name(), "questions": questions}
    req = urllib.request.Request(
        ENDPOINT, method="POST",
        headers={"Authorization": f"Bearer {os.environ['TYPESAFE_API_KEY']}",
                 "Content-Type": "application/json"},
        data=json.dumps(payload).encode(),
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.load(r)
    except urllib.error.HTTPError as e:
        detail = _scrub(e.read().decode()[:300])
        return parse_response(
            {}, seconds=time.perf_counter() - t0,
            skipped=f"http_{e.code}: {detail}",
        )
    except (urllib.error.URLError, OSError, TimeoutError, ValueError) as e:
        return parse_response(
            {}, seconds=time.perf_counter() - t0,
            skipped=_scrub(f"{type(e).__name__}: {e}"[:200]),
        )
    seconds = time.perf_counter() - t0
    if not isinstance(body, dict):
        return parse_response({}, seconds=seconds, skipped="malformed_response")
    return parse_response(body, seconds=seconds)


_SENIORITY_CRITERIA = {
    "Owner/Founder": "Owns or founded the company: owner, founder, co-founder, proprietor, partner, president, managing partner, broker-owner.",
    "C-suite": "C-level officer: CEO, COO, CFO, CTO, CIO, CMO, chief of a function.",
    "VP/Director": "Vice president, SVP, EVP, AVP, director, head of, principal (not owner).",
    "Manager": "Manager, supervisor, lead, foreman — manages people or a function, not an IC.",
    "IC": "Individual contributor: coordinator, specialist, associate, assistant, analyst, agent, technician, clerk.",
    UNKNOWN: "The title does not say. Prefer this over a guess.",
}

_ROLE_CRITERIA = {
    "Executive / Owner": "Owner, founder, president, CEO, principal, partner — the person running the firm.",
    "Operations": "Operations, COO, logistics, supply. Company-level ops, not property-level management.",
    "Sales & BD": "Sales, business development, broker, realtor, growth, marketing, account executive.",
    "Finance": "Finance, accounting, controller, bookkeeping, treasurer, payroll, billing, CFO.",
    "Property Management": "Property manager, community manager, portfolio manager, regional manager, asset manager — managing property for owners.",
    "Leasing": "Leasing, lease, tenant relations.",
    "Maintenance / Facilities": "Maintenance, facilities, engineer, technician, repair, janitor, custodial.",
    "Admin / Office": "Admin, office manager, executive assistant, receptionist, clerk, HR, recruiting.",
    "Other": "A real function that is none of the above.",
    UNKNOWN: "The title does not say. Prefer this over a guess.",
}


def classify_titles(titles: list[str], *, asker=None) -> dict[str, Classification]:
    """Same seam as `llm.classify_titles`: distinct titles in, Classification
    out, missing key means still unknown. One System One call per title
    (seniority and role_type are two questions on the same state). Never
    emits an option Attio would reject."""
    titles = [t for t in dict.fromkeys(t for t in titles if t)]
    if not titles:
        return {}
    asker = asker or ask
    if asker is ask and not available():
        return {}
    questions = {
        "seniority": choice(
            "Pick the seniority this job title implies. Function does not "
            "override level: 'VP of Leasing' is VP/Director.",
            _SENIORITY_CRITERIA,
        ),
        "role_type": choice(
            "Pick the function this job title implies. Function beats level: "
            "'VP of Leasing' is Leasing, not Executive / Owner.",
            _ROLE_CRITERIA,
        ),
    }
    resolved: dict[str, Classification] = {}
    for title in titles:
        resp = asker(f"job title: {title}", questions)
        if resp.skipped:
            continue
        seniority = resp.picked("seniority", allow=SENIORITY)
        role = resp.picked("role_type", allow=ROLE_TYPE)
        if seniority or role:
            resolved[title] = Classification(
                seniority=seniority, role_type=role,
                seniority_from="jev" if seniority else None,
                role_from="jev" if role else None,
            )
    return resolved
