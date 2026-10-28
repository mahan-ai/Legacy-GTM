"""
Reply triage by Jev, TypeSafe AI's classification model.

Every human reply now reaches Luka (`events.py`, 2026-10-07), and only
auto-replies stay quiet. Deciding which is which used to be a keyword regex
that had to learn every new way of saying "out of office" or "no longer
with the company" by hand. Jev answers that judgment instead: one closed
question over the reply text, one answer from a fixed list, with a
confidence. Background and the independent evidence:
`context/research/jev-typesafe-2026-10-05.md` (reply triage is use 3 there).

**One choice question, never yes/no.** The calibration audit in that note
found the same question asked as yes/no several times worse calibrated than
asked as a choice, so `reply_type` is a single choice over `REPLY_TYPES`,
each option carrying its own one-line rubric.

**Optional by construction, same posture as `llm.py`.** No key, an HTTP
error, a timeout or a body we can't read all return `None`, never raise.
`events.py` treats `None` as a human reply (fail open): a missed reply costs
more than one extra ping.

**Nothing private leaves through a log.** The key rides only in the
`Authorization` header; neither it nor the reply text is ever printed,
returned or put in an error. `opener(request, timeout) -> (status, body)`
is the test seam, the same one `tools/linkedin/daily.py`'s `notify_slack`
takes, so the selftest never touches the network.

    python3 -m tools.ingest.jev --selftest          # fixtures only, no network
    python3 -m tools.ingest.jev --classify "TEXT"   # one live call, prints the answer
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

JEV_URL = "https://api.typesafe.ai/v1/systemone"
DEFAULT_MODEL = "jev-latest"
QUESTION = "reply_type"
# Jev reads up to 64k tokens, but a reply's verdict is in its first lines and
# everything after is quoted history and signatures. Independent tests found
# accuracy falls as input grows, so the state is cut, not sent whole.
MAX_STATE_CHARS = 4000
# A bare `Python-urllib` agent tripped Cloudflare's bot check on InboxKit
# (Error 1010, `inboxkit_export.py`); a named agent costs nothing.
USER_AGENT = "gtm-hub-ingest/1.0"

INSTRUCTIONS = ("This is a reply to a cold sales email. Pick the one option that best "
                "describes what the reply says.")

# Option -> rubric. The option names are the vocabulary `events.py` acts on
# (auto-reply, positive, negative, wrong person); the rubric is what Jev reads.
REPLY_TYPES: dict[str, str] = {
    "interested": "wants to talk or learn more, says yes, or asks to be contacted later "
                  "(e.g. \"try back next week\")",
    "meeting_request": "proposes, accepts or asks for a specific time or call",
    "not_interested": "declines or says it is not relevant",
    "unsubscribe": "asks to be removed or not emailed again",
    "referral": "points to a different person to contact",
    # Luka, 2026-10-12 (Jennifer Millican: "I do not oversee those
    # communities..." read not_interested 0.61): a person who still works
    # there but isn't the one for this is a wrong person by company
    # structure, never a no and never a data problem (left_company is the
    # data problem: the contact itself is out of date).
    "wrong_person": "a person who still works there says this is not theirs to handle: they don't "
                    "oversee that property, region or communities, work in a different department, "
                    "or say we have them confused with someone else",
    "question": "asks something without clear interest either way",
    "out_of_office": "automatic away, vacation or leave message",
    "left_company": "says this person no longer works there, or the inbox is closed or unmonitored "
                    "(the contact itself is out of date)",
    "bounce_or_block": "delivery failure, blocked or rejected message, mailbox full",
    # Luka, 2026-10-27 (Erum: "When you like to tour this property. I have sent
    # you a text message." read meeting_request 0.45): "obviously a auto reply
    # or similar ... i want jev to learn to disregard these". Jev can't be
    # fine-tuned; this rubric is the lever, tuned from `reply_agent
    # jev-corrections`. Live 2026-10-27: Erum auto_response 0.96, a listing
    # bot 1.0; Alejandra ("are you interested in the unit?") still question.
    "auto_response": "an automatic or templated response not written to this email personally: "
                     "a listing or rental autoresponder (\"thanks for your interest in the property\", "
                     "\"when would you like to tour\", \"I have sent you a text\", \"apply on our "
                     "website\"), a ticket or CRM acknowledgement",
    "other_human": "anything else written by a person",
}


def _default_opener(request: urllib.request.Request, timeout: float) -> tuple[int, bytes]:
    """`urlopen`, returning `(status, body)`. An HTTP error response (401,
    422, 429, 5xx) is still a definite answer and comes back the same way;
    a transport failure or a timeout raises."""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.getcode(), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def request_body(text: str, model: str = DEFAULT_MODEL) -> dict:
    return {
        "state": text[:MAX_STATE_CHARS],
        "model": model,
        "questions": {
            QUESTION: {"type": "choice", "instructions": INSTRUCTIONS,
                       "criteria": dict(REPLY_TYPES)},
        },
    }


def _parse(raw: bytes, model: str) -> dict | None:
    """The one answer, or None for anything we can't trust: a body that is
    not JSON, no `reply_type` answer, a choice outside `REPLY_TYPES`, or a
    confidence that is not a number in [0, 1]."""
    try:
        body = json.loads(raw)
    except (TypeError, ValueError):
        return None
    answer = ((body.get("answers") or {}).get(QUESTION)
              if isinstance(body, dict) and isinstance(body.get("answers"), dict) else None)
    if not isinstance(answer, dict):
        return None
    choice = answer.get("choice")
    confidence = answer.get("confidence")
    if choice not in REPLY_TYPES or isinstance(confidence, bool) \
            or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
        return None
    raw_probs = answer.get("probabilities")
    probabilities = {k: float(v) for k, v in raw_probs.items()
                     if isinstance(v, (int, float)) and not isinstance(v, bool)} \
        if isinstance(raw_probs, dict) else {}
    return {"type": choice, "confidence": float(confidence),
            "probabilities": probabilities,
            "model": body.get("model") if isinstance(body.get("model"), str) else model}


def _ask(text, *, api_key=None, opener=None, model=DEFAULT_MODEL,
         timeout=5) -> tuple[dict | None, str | None]:
    """`(answer, None)` on success, `(None, why)` otherwise. `why` is a
    short code (`no_key`, `no_text`, `network_error`, `http_<status>`,
    `bad_body`) and never carries the key or the text, so the CLI can say
    why a call failed without `classify_reply` ever having to."""
    key = api_key if api_key is not None else os.environ.get("TYPESAFE_API_KEY", "")
    if not key:
        return None, "no_key"
    if not isinstance(text, str) or not text.strip():
        return None, "no_text"
    request = urllib.request.Request(
        JEV_URL,
        data=json.dumps(request_body(text.strip(), model)).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "User-Agent": USER_AGENT},
        method="POST",
    )
    try:
        status, raw = (opener or _default_opener)(request, timeout)
    except Exception:
        return None, "network_error"
    if not isinstance(status, int) or not 200 <= status < 300:
        return None, f"http_{status}"
    answer = _parse(raw, model)
    return (answer, None) if answer is not None else (None, "bad_body")


def classify_reply(text: str, *, api_key: str | None = None, opener=None,
                   model: str = DEFAULT_MODEL, timeout: float = 5) -> dict | None:
    """`{"type", "confidence", "probabilities", "model"}` for one reply, or
    None on any failure (no key, HTTP error, timeout, bad JSON). Never
    raises. The key comes from `TYPESAFE_API_KEY` when not passed; `opener`
    is the test seam."""
    try:
        answer, _why = _ask(text, api_key=api_key, opener=opener, model=model, timeout=timeout)
    except Exception:
        return None
    return answer


# ───────────────────────────────────────────────────────────────── selftest

def _check(label: str, condition: bool, failures: list[str]) -> None:
    print(f"  {'PASS' if condition else 'FAIL'}  {label}")
    if not condition:
        failures.append(label)


def selftest() -> list[str]:
    """Fake openers only, no network. Returns the failing check labels."""
    import contextlib
    import io

    failures: list[str] = []
    key = "ts-selftest-secret-key"
    reply = "Thanks, try back next week. " + "x" * 5000
    seen: list[tuple[urllib.request.Request, float]] = []

    def opener_returning(status: int, body):
        def _opener(request, timeout):
            seen.append((request, timeout))
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            return status, raw
        return _opener

    good = {"model": "jev-1.13.0",
            "answers": {QUESTION: {"type": "choice", "choice": "interested",
                                   "probabilities": {"interested": 0.82, "question": 0.1},
                                   "confidence": 0.82}},
            "usage": {"input_tokens": 120}}

    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        r_ok = classify_reply(reply, api_key=key, opener=opener_returning(200, good))
        r_401 = classify_reply(reply, api_key=key, opener=opener_returning(401, {"error": "bad key"}))
        r_429 = classify_reply(reply, api_key=key, opener=opener_returning(429, b"slow down"))

        def _timeout(request, timeout):
            raise TimeoutError("timed out")

        r_timeout = classify_reply(reply, api_key=key, opener=_timeout)
        r_malformed = classify_reply(reply, api_key=key, opener=opener_returning(200, b"{not json"))
        off_list = json.loads(json.dumps(good))
        off_list["answers"][QUESTION]["choice"] = "maybe"
        r_off_list = classify_reply(reply, api_key=key, opener=opener_returning(200, off_list))
        no_conf = json.loads(json.dumps(good))
        del no_conf["answers"][QUESTION]["confidence"]
        r_no_conf = classify_reply(reply, api_key=key, opener=opener_returning(200, no_conf))
        calls_before_no_key = len(seen)
        prior_env = os.environ.pop("TYPESAFE_API_KEY", None)
        try:
            r_no_key = classify_reply(reply, opener=opener_returning(200, good))
        finally:
            if prior_env is not None:
                os.environ["TYPESAFE_API_KEY"] = prior_env
        no_key_calls = len(seen) - calls_before_no_key
        r_empty = classify_reply("   ", api_key=key, opener=opener_returning(200, good))

    print("classify_reply")
    _check("success: type, confidence, probabilities and model come back",
           r_ok == {"type": "interested", "confidence": 0.82,
                    "probabilities": {"interested": 0.82, "question": 0.1},
                    "model": "jev-1.13.0"}, failures)
    _check("401 -> None", r_401 is None, failures)
    _check("429 -> None", r_429 is None, failures)
    _check("timeout -> None, never raises", r_timeout is None, failures)
    _check("malformed body -> None", r_malformed is None, failures)
    _check("a choice outside the option list -> None", r_off_list is None, failures)
    _check("no confidence -> None", r_no_conf is None, failures)
    _check("no key (env unset, none passed) -> None", r_no_key is None, failures)
    _check("no key -> no request made at all", no_key_calls == 0, failures)
    _check("empty text -> None", r_empty is None, failures)
    _check("the why-codes name the failure without the key or the text",
           [_ask(reply, api_key=key, opener=opener_returning(s, b))[1]
            for s, b in ((401, b"{}"), (200, b"nope"))] == ["http_401", "bad_body"]
           and _ask(reply, api_key="", opener=opener_returning(200, good))[1] == "no_key",
           failures)

    print("the request")
    request, timeout = seen[0]
    body = json.loads(request.data)
    question = body["questions"][QUESTION]
    _check("POSTs to the systemone endpoint",
           request.full_url == JEV_URL and request.get_method() == "POST", failures)
    _check("Bearer key in the Authorization header",
           request.get_header("Authorization") == f"Bearer {key}", failures)
    _check("model jev-latest by default", body["model"] == "jev-latest", failures)
    _check("one choice question, reply_type, never yes/no",
           list(body["questions"]) == [QUESTION] and question["type"] == "choice", failures)
    _check("the twelve options, each with its rubric (wrong_person 2026-10-12, auto_response 2026-10-27)",
           list(question["criteria"]) == list(REPLY_TYPES) and len(REPLY_TYPES) == 12
           and "wrong_person" in REPLY_TYPES and "auto_response" in REPLY_TYPES
           and all(question["criteria"].values()), failures)
    _check(f"state truncated to {MAX_STATE_CHARS} characters",
           len(body["state"]) == MAX_STATE_CHARS and body["state"].startswith("Thanks, try back"),
           failures)
    _check("timeout passed through (default 5 s)", timeout == 5, failures)

    print("nothing private in the output")
    printed = out.getvalue()
    _check("the key is never printed", key not in printed, failures)
    _check("the reply text is never printed", "try back next week" not in printed, failures)

    print(f"\n{len(failures)} failing check(s)" if failures else "\nall jev checks passed")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--selftest", action="store_true", help="fake openers only, no network")
    parser.add_argument("--classify", metavar="TEXT",
                        help="one live call with TYPESAFE_API_KEY from the environment")
    args = parser.parse_args(argv)

    if args.selftest:
        return 0 if not selftest() else 1
    if args.classify is not None:
        answer, why = _ask(args.classify)
        if answer is None:
            print(f"no answer: {why}", file=sys.stderr)
            return 1
        print(json.dumps(answer, indent=2))
        return 0
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
