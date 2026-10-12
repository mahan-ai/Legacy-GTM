"""
Named pointer ask (Luka, 2026-10-12; decisions.md 2026-10-12).

"this type of 'Hey does John run leasing? intro?' approach i want for most
responses like this from l3s and l4s. it requires research and then to look
very genuine." A sales-lane reply from the wrong person (Jennifer Millican,
"I do not oversee those communities...") or from an L1/L2 (Brittany, a
Leasing Specialist who read our email as a renter inquiry) gets a draft
that names the head of leasing or head of operations there and asks for the
intro, instead of a generic "who runs leasing at <company>?" or a pitch.
Luka, same day: "i wouldn't go soo high to csuite. i'd ask an into to the
head of leasing or head of operations": never an executive or an owner.

This module is the pure half: who may be named, the two model contracts,
the guards on what the model returns, and the draft hint. The live flow
(Attio read, the model calls, Exa) runs inside the reply agent
(`reply_agent.Agent._pointer`).

- **Who is asked about.** Attio first (the people finder's output is
  already there): people at the lead's company, minus the sender and
  anyone do-not-contact, kept only when a head of leasing or operations:
  persona Head of leasing / Head of operations, or an L3 title for leasing
  or operations ("Director of Operations", "VP of Leasing"). Never C-suite,
  an owner, partner or principal, and never a property or community
  manager (Luka, 2026-10-08). Opus 5.5 picks one or none (`pointer_pick`);
  none comes with one web search query for the head of leasing/operations.
- **Fallback research.** One Exa search, then `pointer_web` reads the
  results. Code guards the answer: the name must be written in the result
  it cites, the title must be a head of leasing or operations by the same
  rule (L3 by `enrich.target_level`, never an executive, owner, property or
  community manager). Nobody qualifies: no pointer, the generic ask.
- **The draft.** `pointer_extra`: short and genuine, the name as written
  (never he/she), one ask: do they run leasing there, would you mind
  introducing us. Always a draft for Luka, never auto-sent.

    python3 -m tools.ingest.pointer --selftest
"""
from __future__ import annotations

import argparse
import re
import sys

from .enrich import target_level
from .reply_text import short_company_name

# Luka, 2026-10-12: "i wouldn't go soo high to csuite. i'd ask an into to the
# head of leasing or head of operations". L3 only; never C-suite.
TARGET_LEVELS = frozenset({"L3"})
TARGET_PERSONAS = frozenset({"Head of leasing", "Head of operations"})
# The replier levels whose reply gets the ask without being a wrong person.
REPLIER_LEVELS = frozenset({"L1", "L2"})
POINTER_TYPE = "pointer ask"
# Luka, 2026-10-08: never property managers or community managers.
_NOT_TARGET = re.compile(r"(?i)\b(property|community)\s+manager")
# Executives and owners are never named ("Vice President, Director of Property
# Operations" is an ops head, "President and CEO" is not).
_EXECUTIVE = re.compile(
    r"(?i)\b(ceo|coo|cfo|cto|cmo|chief|owner|co-?owner|founder|co-?founder|partner|principal)\b"
    r"|(?<!vice )(?<!vice-)\bpresident\b")
# The function a head runs: leasing or operations (property management counts).
_HEAD_FUNCTION = re.compile(r"(?i)\b(leasing|lease|operations|ops|property management)\b")
MAX_CANDIDATES = 25
MAX_REPLY_CHARS = 1500
MAX_EMAIL_CHARS = 1200
MAX_RESULT_CHARS = 1500


def _clean(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _first(value):
    """A flattened Attio value may be a list (multi values): its first."""
    if isinstance(value, list):
        return value[0] if value else None
    return value


def replier_level(lead: dict | None, ev: dict | None = None) -> str | None:
    """The sender's level: Attio's target_level (prod `lead["person"]`), the
    dev fixture's, else the level their title reads as."""
    lead = lead or {}
    person = lead.get("person") if isinstance(lead.get("person"), dict) else {}
    level = _first(person.get("target_level")) or lead.get("target_level")
    if level in ("L1", "L2", "L3", "L4"):
        return level
    title = _first(person.get("job_title")) or lead.get("job_title") or (ev or {}).get("job_title")
    return target_level(str(title)) if title else None


def is_head_title(title: str | None) -> bool:
    """An L3 title for leasing or operations ("Director of Operations", "VP of
    Leasing"), never an executive, owner, property or community manager."""
    title = _clean(title)
    return (bool(title) and not _NOT_TARGET.search(title) and not _EXECUTIVE.search(title)
            and bool(_HEAD_FUNCTION.search(title)) and target_level(title) in TARGET_LEVELS)


def is_target(candidate: dict) -> bool:
    """A head of leasing or operations: persona Head of leasing / Head of
    operations, or an L3 leasing/operations title. Never C-suite, an
    executive or owner title, a property or community manager."""
    title = str(candidate.get("title") or "")
    if _NOT_TARGET.search(title) or _EXECUTIVE.search(title) or candidate.get("persona") == "C-suite" \
            or candidate.get("level") == "L4":
        return False
    return candidate.get("persona") in TARGET_PERSONAS or is_head_title(title)


def candidates_from_attio(records: list[dict], *, exclude_id: str | None = None,
                          exclude_email: str | None = None, exclude_name: str | None = None) -> list[dict]:
    """Attio people records -> candidates (`id` = the record id), the sender
    and anyone do-not-contact left out. Not yet filtered to targets."""
    from .attio import Attio
    out, seen = [], set()
    for record in records or []:
        rid = Attio.record_id(record)
        name = _clean(Attio.value(record, "name"))
        emails = [str(e.get("email_address") or "").lower()
                  for e in (record.get("values") or {}).get("email_addresses") or []]
        if not name or rid == exclude_id or (exclude_email and exclude_email.lower() in emails) \
                or (exclude_name and name.lower() == _clean(exclude_name).lower()) \
                or Attio.value(record, "do_not_contact") is True or name.lower() in seen:
            continue
        seen.add(name.lower())
        out.append({"id": rid, "name": name, "title": _clean(Attio.value(record, "job_title")),
                    "level": Attio.value(record, "target_level"),
                    "persona": Attio.value(record, "persona"),
                    "contact_status": Attio.value(record, "contact_status")})
    return out


def candidates_from_fixture(lead: dict | None, *, exclude_name: str | None = None) -> list[dict]:
    """Dev: the fixture company's `colleagues` (the same fields Attio gives)."""
    out = []
    for i, c in enumerate(((lead or {}).get("company") or {}).get("colleagues") or []):
        name = _clean(c.get("name"))
        if not name or (exclude_name and name.lower() == _clean(exclude_name).lower()) \
                or c.get("do_not_contact") is True:
            continue
        out.append({"id": f"fixture-{i}", "name": name, "title": _clean(c.get("title")),
                    "level": c.get("target_level"), "persona": c.get("persona"),
                    "contact_status": c.get("contact_status")})
    return out


def targets(candidates: list[dict]) -> list[dict]:
    """Only the people who may be named, at most `MAX_CANDIDATES`, each with a
    short id (`c1`, `c2`, ...) the model answers with."""
    kept = [c for c in candidates if is_target(c)][:MAX_CANDIDATES]
    return [{**c, "ref": f"c{i + 1}"} for i, c in enumerate(kept)]


def company_facts(lead: dict | None, ev: dict | None = None) -> dict:
    """Name, domain, size, sub-niche, location, description: from Attio's
    flattened company (prod) or the fixture company (dev)."""
    company = (lead or {}).get("company") or {}
    facts = {
        "name": _first(company.get("name")) or (ev or {}).get("company_name"),
        "domain": _first(company.get("domains")) or company.get("domain"),
        "size": _first(company.get("employee_range")) or company.get("units"),
        "sub_niche": company.get("sub_niche"),
        "location": _first(company.get("primary_location")) or company.get("location"),
        "description": _first(company.get("description")),
    }
    out = {}
    for k, v in facts.items():
        v = ", ".join(str(x) for x in v) if isinstance(v, list) else _clean(v)
        if v:
            out[k] = v[:400]
    return out


# ──────────────────────────────────────────────────────────────── model contracts

PICK_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "pick": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "why": {"type": "string"},
        "search_query": {"anyOf": [{"type": "string"}, {"type": "null"}]},
    },
    "required": ["pick", "why", "search_query"],
}

PICK_INSTRUCTIONS = """You route one cold-email conversation to the person who runs leasing at a property management company. Someone at the company replied, and they are not that person. Choose who Luka should ask about.

Rules
- Only someone from the candidate list, by their ref (c1, c2, ...). Pick one only when their title says they run leasing or operations for the whole company, or for the region or property the reply points to.
- Prefer a head of leasing over a head of operations. Never pick an executive or an owner (no CEO, COO, president, owner, founder, partner or principal): Luka asks the head of leasing or operations, never the C-suite.
- Never a CFO, counsel, HR, IT, marketing, accounting or maintenance title.
- If the sender says they only cover one region, property or team, prefer someone covering the one we asked about, or the whole company. A peer who covers yet another region is not a fit.
- Someone we already emailed with no reply is still a fine pick: an intro from a colleague is the point.
- If nobody clearly fits, pick null and write ONE web search query that would find their head of leasing or head of operations: the company name, the region or property if the reply names one, and words like "director of leasing", "vice president of leasing", "director of operations". Otherwise search_query null.
- why: one short line.
Return only the JSON object."""

WEB_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "name": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "title": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "source_url": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "why": {"type": "string"},
    },
    "required": ["name", "title", "source_url", "why"],
}

WEB_INSTRUCTIONS = """You read web search results to find who runs leasing at one property management company. Someone there replied to a cold email and is not that person.

Rules
- Only a person a result names at this exact company (same company name or website). Their name exactly as the result writes it.
- Their title must say they head leasing or operations (vice president, director, head or regional director of leasing or operations). Never an executive or owner (CEO, COO, president, owner, founder, partner, principal), never a property manager, community manager, leasing agent or consultant, and never the sender.
- If the reply points to a region or property, prefer the person covering it.
- Nothing clear: name, title and source_url all null.
- source_url: the url of the result that names them. why: one short line.
Return only the JSON object."""


def _sender_lines(company: dict, sender: dict, reply_text: str, our_email: str) -> list[str]:
    lines = ["Company: " + " · ".join(f"{k}: {v}" for k, v in company.items()) if company else
             "Company: unknown",
             f"Sender: {sender.get('name') or 'unknown'} · title: {sender.get('title') or 'unknown'}"
             f" · level: {sender.get('level') or 'unknown'}",
             "", "Their reply:", (reply_text or "(no text)")[:MAX_REPLY_CHARS]]
    if our_email:
        lines += ["", "Our first email to them:", our_email[:MAX_EMAIL_CHARS]]
    return lines


def pick_messages(company: dict, sender: dict, reply_text: str, our_email: str,
                  candidates: list[dict]) -> list[dict]:
    rows = [f"{c['ref']} · {c['name']} · {c.get('title') or 'no title'} · level {c.get('level') or '?'}"
            f" · persona {c.get('persona') or '?'}"
            + (f" · {c['contact_status']}" if c.get("contact_status") else "")
            for c in candidates]
    lines = _sender_lines(company, sender, reply_text, our_email)
    lines += ["", "Candidates (people on file at the company):"] + (rows or ["(none on file)"])
    lines += ["", "Return the JSON object."]
    return [{"role": "system", "content": PICK_INSTRUCTIONS},
            {"role": "user", "content": "\n".join(lines)}]


def web_messages(company: dict, sender: dict, reply_text: str, query: str,
                 results: list[dict]) -> list[dict]:
    rows = []
    for i, r in enumerate(results or []):
        rows += [f"[{i + 1}] {_clean(r.get('title'))} · {r.get('url') or ''}",
                 _clean(r.get("text"))[:MAX_RESULT_CHARS], ""]
    lines = _sender_lines(company, sender, reply_text, "")
    lines += ["", f"Web search: {query}", ""] + (rows or ["(no results)"])
    lines += ["Return the JSON object."]
    return [{"role": "system", "content": WEB_INSTRUCTIONS},
            {"role": "user", "content": "\n".join(lines)}]


def resolve_pick(out: dict | None, candidates: list[dict]) -> dict | None:
    """The picked candidate as a pointer, or None (no pick, an unknown ref)."""
    ref = str((out or {}).get("pick") or "").strip()
    found = next((c for c in candidates if ref and ref in (c["ref"], c["id"])), None)
    if not found:
        return None
    return {"name": found["name"], "title": found.get("title") or "", "source": "attio",
            "url": None, "why": _clean((out or {}).get("why"))[:200], "record_id": found["id"]}


def search_query(out: dict | None) -> str:
    return _clean((out or {}).get("search_query"))[:200]


def resolve_web(out: dict | None, results: list[dict], *, sender_name: str | None = None
                ) -> tuple[dict | None, str]:
    """The web pick as a pointer, or (None, why it was refused): the name
    must be written in the result it cites (any result when it cites none),
    the title must be a head of leasing or operations (`is_head_title`:
    L3, never an executive, owner, property or community manager), and it
    is never the sender."""
    out = out or {}
    name, title = _clean(out.get("name")), _clean(out.get("title"))
    if not name:
        return None, "no name"
    if sender_name and name.lower() == _clean(sender_name).lower():
        return None, "the sender"
    url = _clean(out.get("source_url"))
    pool = [r for r in results or [] if url and _clean(r.get("url")) == url] or \
        ([] if url else list(results or []))
    if not any(name.lower() in (_clean(r.get("title")) + " " + _clean(r.get("text"))).lower()
               for r in pool):
        return None, "name not in the cited result"
    if not is_head_title(title):
        return None, f"not a head of leasing or operations ({title or 'no title'})"
    return {"name": name, "title": title, "source": "web", "url": url or None,
            "why": _clean(out.get("why"))[:200]}, ""


def label(pointer: dict) -> str:
    """"Anne Ficeli, President (Attio)" / "..., VP Operations (web: <url>)"."""
    where = "Attio" if pointer.get("source") == "attio" else (
        f"web: {pointer['url']}" if pointer.get("url") else "web")
    who = ", ".join(p for p in (pointer.get("name"), pointer.get("title")) if p)
    return f"{who} ({where})"


# Luka, 2026-10-12 (the dev drafts were one bare question): "i would share a little bit more
# about us. I typically like to do that in a 5 step hamburger. intro like 3 bulletin points
# short. and action oriented final CTA asking them for the intro question. remember needs to be
# personalized to their role/level". Every intro ask (named, unnamed, wrong person) is this shape.
HAMBURGER = (
    "Write reply_text in Luka's 5-part hamburger, each part on its own line, nothing else:\n"
    "1. The intro, 2 to 3 short lines that lead up to the list, never straight into it (Luka: "
    "\"you need to lead up to it\"). First: {opening} Then one line in this spirit, in your own "
    "words, naming the problem we reached out about, the one a person in their seat has ({problem}), "
    "and {leadup}, like: \"{leadup_example}\" (Luka, 2026-10-12: \"lead with the problem. then offer "
    "our solution ... perosna specific, not generic\"). Then a line ending in a "
    "colon, the first half of a sentence the bullets finish, like: \"{lead_in}\" Both are examples, "
    "never a template: say it your own way (Luka: \"not to over use this in every case\").\n"
    "2-4. Three short bullets that finish that sentence, each line starting with \"- \" and an -ing "
    "verb (answering, booking, handing, ...), each under 12 words, each one thing we do, written for "
    "them as {who}: {angle} Only facts nairon.md gives (never a number, promise, name or feature it "
    "does not give), never the video, never explain their own business to them, no em dashes.\n"
    "5. The last line is the ask: {ask}\n"
    "Call the company \"{company}\", the name people say, never its full name (Luka: \"leasing "
    "at Atrium\", never \"leasing at Atrium Management Company\"). No link, no times, no price.\n"
    "Shape only, never copy it:\n{shape}")
# Examples, never a template (Luka, 2026-10-12: "not to over use this in every case"): one is
# picked per lead, so two leads never get the same suggested wording, and the model rewords it.
LEAD_UPS = (
    "I was emailing earlier because {problem}, so I thought {tail}.",
    "My note was about how {problem}, so I figured {tail}.",
    "I reached out because {problem}, so I thought {tail}.",
)
# The problem a person in their seat has (Luka, 2026-10-12: "the problem should be perosna
# specific, not generic"); the same map as the sales playbook and human-copy rule 13.
ROLE_PROBLEMS = {
    "L1": "calls on your listings come in while you're out on a showing or gone for the day",
    "L2": "your team can't get to every call, nights and weekends included",
    "L3": "calls across your communities go unanswered after hours",
    "L4": "the inquiries that would fill your units come in after hours with nobody to answer",
}
LEAD_INS = (
    "At Nairon we typically help leasing teams with that by:",
    "At Nairon we usually help with that by:",
    "We help leasing teams with that by:",
)


def _variant(seed: str | None, options: tuple, salt: str) -> str:
    """The same lead always gets the same example; different leads spread out."""
    import hashlib
    digest = hashlib.sha256(f"{salt}:{str(seed or '').lower()}".encode()).hexdigest()
    return options[int(digest, 16) % len(options)]
# What the bullets speak to, by the sender's level (Luka, 2026-09-05: L1/L2 copy is about their
# day, L3/L4 about the operation and the business).
ROLE_ANGLES = {
    "L1": "their day on the leasing desk: the calls they can't get to, nights and weekends, tours "
          "landing on their calendar, their team still running every tour.",
    "L2": "running their leasing team's day: the calls nobody gets to, nights and weekends, tours "
          "booked onto the team's calendar, the team still running every tour.",
    "L3": "running the operation: leasing calls answered across their communities, tours booked "
          "onto the team's calendar, live in 48 hours with about an hour of their team's time.",
    "L4": "the business: tours booked from calls that go unanswered today, free for 30 days with "
          "nothing to cancel, live in 48 hours.",
}
_EXAMPLE_BULLETS = {
    "desk": ("- answering the calls nobody gets to, nights and weekends\n"
             "- booking tours straight onto your calendar\n"
             "- handing anything tricky back to your team"),
    "ops": ("- answering every leasing call your communities miss\n"
            "- booking tours onto your team's calendar, they still run every tour\n"
            "- going live in 48 hours, about an hour of your team's time"),
}
# Luka, 2026-10-12 (the Brittany dev draft opened "appreciate you getting back to me so fast"
# to "Sorry for the delayed response!"): never a line about their reply speed.
REPLY_SPEED_RULE = ('Never comment on how fast or slow they replied: if they apologise for a late '
                    'reply, a plain "no worries" or just thanks, never praise their speed.')
WRONG_PERSON_OPENING = ("Thank them and say sorry for the mix-up in one line. If the reply points to "
                        "a region or property, the ask names it. " + REPLY_SPEED_RULE)
LEVEL_OPENING = ("If they misread our email (a renter question, listing details, a tour), thank "
                 "them and say plainly in one line that you're not a renter; otherwise a short "
                 "thanks. " + REPLY_SPEED_RULE)
POINTER_EXTRA = (
    "POINTER ASK (Luka, 2026-10-12): research says {name}{title} looks like the person who runs "
    "leasing at {company}. Ask about them by name. intent other; auto_send_ok false; offer_times "
    "false; booking kind none; follow_up_date null. Genuine, like a person who looked them up. "
    "Use the name as written ({first} after the first mention). Never he, she, his, her or him: "
    "say the name. Never say how you found the name (no \"came up\", \"looked into\", \"found\", "
    "\"saw\"): the question just names them (human-copy: never narrate the discovery).\n{hamburger}")
# Luka, 2026-10-12 (the Brittany dev draft, no head found, pitched the tour video): "we dont
# want to send videos to agents ... we want to ask for intros to their managers etc." An
# L1/L2 with no named head still gets the intro ask, never the video.
INTRO_EXTRA = (
    "INTRO ASK (Luka, 2026-10-12): they work in leasing but are not the one who decides. We want "
    "an intro to their manager, whoever runs leasing or operations at {company}. intent other; "
    "auto_send_ok false; offer_times false; booking kind none; follow_up_date null. Never offer "
    "the video.\n{hamburger}")
WRONG_PERSON_SALES_EXTRA = (
    "WRONG PERSON, A PERSON WROTE THIS: they tell us we have the wrong person (they don't work at "
    "that property or company, don't handle this, or we have them confused). It is a chance to find "
    "the right person, never a no. intent other; auto_send_ok false; offer_times false; booking kind "
    "none; follow_up_date null. If they name the right person, the ask is a quick intro to them or "
    "their email instead.\n{hamburger}")


def sender_title(lead: dict | None, ev: dict | None = None) -> str:
    """The sender's job title: Attio's (prod `lead["person"]`), the fixture's, the event's."""
    lead = lead or {}
    person = lead.get("person") if isinstance(lead.get("person"), dict) else {}
    return _clean(_first(person.get("job_title")) or lead.get("job_title") or (ev or {}).get("job_title"))


def hamburger(*, company: str, level: str | None, title: str | None, opening: str, ask: str,
              intro_shape: str, ask_shape: str, leadup: str, tail: str, seed: str | None = None) -> str:
    """The 5-part shape (Luka, 2026-10-12): the intro leads up to the list ("I was emailing
    earlier because ..., so I thought ..."), "At Nairon we typically help leasing teams by:",
    three bullets that finish it, aimed at the sender's role and level, then the ask."""
    level = level if level in ROLE_ANGLES else "L1"
    who = f"{title} ({level})" if title else f"someone at level {level}"
    bullets = _EXAMPLE_BULLETS["desk" if level in ("L1", "L2") else "ops"]
    problem = ROLE_PROBLEMS[level]
    leadup_example = _variant(seed, LEAD_UPS, "leadup").format(problem=problem, tail=tail)
    lead_in = _variant(seed, LEAD_INS, "leadin")
    return HAMBURGER.format(opening=opening, leadup=leadup, leadup_example=leadup_example, lead_in=lead_in,
                            problem=problem,
                            who=who, angle=ROLE_ANGLES[level], ask=ask, company=company,
                            shape=f"{intro_shape}\n{leadup_example}\n{lead_in}\n{bullets}\n{ask_shape}")


def _org(company: str | None, default: str) -> str:
    # "Atrium Management Company" -> "Atrium": the name people say, never the full one
    # (Luka, 2026-10-12: "THIS SHOULD BE just 'leasing at Atrium'").
    return short_company_name(_clean(company)) or default


def intro_extra(company: str | None, *, level: str | None = None, title: str | None = None,
                seed: str | None = None) -> str:
    """The L1/L2 ask when research named nobody: who runs leasing there."""
    org = _org(company, "your company")
    return INTRO_EXTRA.format(company=org, hamburger=hamburger(
        company=org, level=level, title=title, opening=LEVEL_OPENING,
        ask=f"who runs leasing at {org}, and would they mind pointing you to them or introducing us.",
        intro_shape="Thanks, appreciate it, and I should have been clearer, I'm not a renter.",
        leadup="why it's worth a word with whoever runs leasing there", seed=seed,
        tail="it'd be worth a word with whoever runs leasing",
        ask_shape=f"Who runs leasing at {org}? Would you mind pointing me to them?"))


def wrong_person_sales_extra(company: str | None, *, level: str | None = None,
                             title: str | None = None, seed: str | None = None) -> str:
    """A sales wrong person when research named nobody: who runs leasing there."""
    org = _org(company, "the company")
    return WRONG_PERSON_SALES_EXTRA.format(hamburger=hamburger(
        company=org, level=level, title=title, opening=WRONG_PERSON_OPENING,
        ask=f"who runs leasing at {org}? (for that property if the reply names one), and their "
            f"name or email.",
        intro_shape="Thanks for letting me know, and sorry for the mix-up.",
        leadup="why they might know who'd want to hear about it", seed=seed,
        tail="you might know who'd want to hear about it",
        ask_shape=f"Who runs leasing at {org}? Their name or email would be a big help."))


def pointer_extra(pointer: dict, company: str | None, *, wrong_person: bool,
                  level: str | None = None, title: str | None = None, seed: str | None = None) -> str:
    name = pointer["name"]
    first = name.split()[0] if name.split() else name
    org = _org(company, "the company")
    if wrong_person:
        intro_shape = "Thanks for letting me know, and sorry for the mix-up."
        ask_shape = f"Is {name} the right person for leasing at {org}? If so, would you mind introducing us?"
    else:
        intro_shape = "Thanks, that's kind of you, and I should have been clearer, I'm not a renter."
        ask_shape = f"Does {name} run leasing at {org}? If so, would you mind introducing us?"
    return POINTER_EXTRA.format(
        name=name, title=f" ({pointer['title']})" if pointer.get("title") else "",
        company=org, first=first, hamburger=hamburger(
            company=org, level=level, title=title,
            opening=WRONG_PERSON_OPENING if wrong_person else LEVEL_OPENING,
            ask=f"is {name} the one who runs leasing there, and would they mind introducing us "
                f"(or pointing you to {first}).",
            leadup=f"why {first} looks like the right person to talk to", seed=seed,
            tail=f"{first} might be the right person to talk to",
            intro_shape=intro_shape, ask_shape=ask_shape))


# ───────────────────────────────────────────────────────────────── selftest

def _check(label_: str, condition: bool, failures: list[str]) -> None:
    print(f"  {'PASS' if condition else 'FAIL'}  {label_}")
    if not condition:
        failures.append(label_)


def selftest() -> list[str]:
    """Pure checks only, no network. Returns the failing check labels."""
    failures: list[str] = []
    print("pointer: who may be named, the model contracts, the guards (2026-10-12)")
    colleagues = [
        {"name": "Anne Ficeli", "title": "President", "target_level": "L4", "persona": "C-suite"},
        {"name": "Gail Lopez", "title": "Property Manager", "target_level": "L1"},
        {"name": "Carey Ferreri", "title": "Regional Property Manager", "target_level": "L2"},
        {"name": "Marcia Hayward", "title": "Director of Operations", "target_level": "L3",
         "persona": "Head of operations"},
        {"name": "Lori D", "title": "Leasing & Marketing Specialist", "target_level": "L1"},
        {"name": "Brittany Testcase", "title": "Leasing Specialist", "target_level": "L1"},
        {"name": "Pat Gone", "title": "CEO", "target_level": "L4", "do_not_contact": True},
    ]
    lead = {"name": "Brittany Testcase", "job_title": "Leasing Specialist", "target_level": "L1",
            "company": {"name": "Pure Real Estate Management", "domain": "pure.example",
                        "colleagues": colleagues}}
    raw = candidates_from_fixture(lead, exclude_name="Brittany Testcase")
    kept = targets(raw)
    _check("fixture candidates: the sender and a do-not-contact are left out",
           [c["name"] for c in raw] == ["Anne Ficeli", "Gail Lopez", "Carey Ferreri",
                                        "Marcia Hayward", "Lori D"], failures)
    _check("targets: only a head of leasing or operations (the President, a property manager, a "
           "Regional Property Manager all out), refs c1..",
           [(c["ref"], c["name"]) for c in kept] == [("c1", "Marcia Hayward")], failures)
    _check("is_target (Luka 2026-10-12: 'i wouldn't go soo high to csuite'): heads of leasing and "
           "operations in; a C-suite persona, L4, President, COO, Partner, Principal, owner, CFO, a "
           "community manager, marketing, a leasing manager out",
           is_target({"title": "VP of Leasing"}) and is_target({"title": "Director of Operations"})
           and is_target({"title": "Vice President, Director of Property Operations, Michigan",
                          "level": "L3"})
           and is_target({"title": "", "persona": "Head of leasing"})
           and is_target({"title": "Regional Director of Leasing"})
           and not is_target({"title": "", "persona": "C-suite"})
           and not is_target({"title": "Executive Vice President and COO", "level": "L4"})
           and not is_target({"title": "President", "persona": "Head of operations"})
           and not is_target({"title": "Principal Partner"}) and not is_target({"title": "Partner"})
           and not is_target({"title": "Owner"}) and not is_target({"title": "Chief Operating Officer"})
           and not is_target({"title": "Corporate Counsel and CFO", "level": "L3"})
           and not is_target({"title": "Community Manager", "level": "L3"})
           and not is_target({"title": "Director of Marketing", "level": "L3"})
           and not is_target({"title": "Leasing Manager", "level": "L2"}), failures)
    _check("replier_level: Attio's target_level, the fixture's, else the title's",
           replier_level({"person": {"target_level": "L2", "job_title": "Owner"}}) == "L2"
           and replier_level(lead) == "L1"
           and replier_level({"person": {"job_title": ["Leasing Consultant"]}}) == "L1"
           and replier_level({}, {"job_title": "Owner"}) == "L4"
           and replier_level({"source": "dev_fixture", "missing": True}) is None, failures)

    from .attio import Attio  # noqa: F401  (the record helpers only, no network)

    def person(rid, name, title, level=None, persona=None, email=None, dnc=None):
        values = {"name": [{"full_name": name}], "job_title": [{"value": title}],
                  "email_addresses": [{"email_address": email}] if email else []}
        if level:
            values["target_level"] = [{"option": {"title": level}}]
        if persona:
            values["persona"] = [{"option": {"title": persona}}]
        if dnc is not None:
            values["do_not_contact"] = [{"value": dnc}]
        return {"id": {"record_id": rid}, "values": values}

    attio = candidates_from_attio(
        [person("p1", "Jennifer Millican", "VP Ops, Florida", "L3", email="jen@x.com"),
         person("p2", "Joseph Kincaid", "VP Ops, Michigan", "L3", "Head of operations"),
         person("p3", "Rob Risman", "President and CEO", "L4", "C-suite", dnc=True),
         person("p4", "Lee Andrews", "Leasing Manager", "L2", "Leasing manager")],
        exclude_id="p1", exclude_email="jen@x.com")
    _check("Attio candidates: the sender (by id or email) and do_not_contact left out, fields read",
           [(c["id"], c["level"], c["persona"]) for c in attio]
           == [("p2", "L3", "Head of operations"), ("p4", "L2", "Leasing manager")], failures)

    msgs = pick_messages({"name": "Pure Real Estate Management"},
                         {"name": "Brittany", "title": "Leasing Specialist", "level": "L1"},
                         "We have a couple of options at Village East.", "Hi Brittany, ...", kept)
    user = msgs[1]["content"]
    _check("pick prompt: the reply, our email and each candidate with its ref",
           "Village East" in user and "Our first email" in user
           and "c1 · Marcia Hayward · Director of Operations · level L3" in user
           and "Anne Ficeli" not in user and "Never a CFO" in msgs[0]["content"]
           and "Never pick an executive or an owner" in msgs[0]["content"]
           and "head of leasing or head of operations" in msgs[0]["content"]
           and "Never an executive or owner" in WEB_INSTRUCTIONS, failures)
    picked = resolve_pick({"pick": "c1", "why": "runs operations", "search_query": None}, kept)
    _check("resolve_pick: the ref -> the candidate, source attio; an unknown ref or null -> None",
           picked == {"name": "Marcia Hayward", "title": "Director of Operations", "source": "attio",
                      "url": None, "why": "runs operations", "record_id": "fixture-3"}
           and resolve_pick({"pick": "c9", "why": "", "search_query": None}, kept) is None
           and resolve_pick({"pick": None, "why": "", "search_query": "q"}, kept) is None, failures)
    _check("search_query: trimmed, '' when null",
           search_query({"search_query": "  Pure Real Estate Management director of leasing "})
           == "Pure Real Estate Management director of leasing"
           and search_query({"search_query": None}) == "", failures)

    results = [{"title": "Our team | Atrium Management", "url": "https://atrium.example/team",
                "text": "Jane Roe, Vice President of Operations, oversees leasing across our portfolio."},
               {"title": "Atrium on LinkedIn", "url": "https://linkedin.example/atrium",
                "text": "Sam Poe, Property Manager at Atrium."}]
    ok, why_ok = resolve_web({"name": "Jane Roe", "title": "Vice President of Operations",
                              "source_url": "https://atrium.example/team", "why": "team page"}, results)
    _check("resolve_web: a name written in its cited result, an L3/L4 title -> a web pointer",
           ok == {"name": "Jane Roe", "title": "Vice President of Operations", "source": "web",
                  "url": "https://atrium.example/team", "why": "team page"} and why_ok == "", failures)
    bad_name, why_name = resolve_web({"name": "John Doe", "title": "President",
                                      "source_url": "https://atrium.example/team", "why": ""}, results)
    wrong_cite, _ = resolve_web({"name": "Jane Roe", "title": "Vice President of Operations",
                                 "source_url": "https://linkedin.example/atrium", "why": ""}, results)
    pm, why_pm = resolve_web({"name": "Sam Poe", "title": "Property Manager",
                              "source_url": "https://linkedin.example/atrium", "why": ""}, results)
    sender, _ = resolve_web({"name": "Jane Roe", "title": "VP Operations", "source_url": None, "why": ""},
                            results, sender_name="jane roe")
    _check("resolve_web refuses: a name not in the results, a name cited from the wrong result, a "
           "property manager, the sender, no name",
           bad_name is None and why_name == "name not in the cited result" and wrong_cite is None
           and pm is None and why_pm.startswith("not a head of leasing or operations") and sender is None
           and resolve_web({"name": None, "title": None, "source_url": None, "why": ""}, results)[0] is None,
           failures)
    exec_results = [{"title": "Meet Our Team | Atrium", "url": "https://atrium.example/our-team",
                     "text": "Adam Wonus, Partner. Pat Lee, President and CEO. Kim Day, Director of Leasing."}]
    partner, why_partner = resolve_web({"name": "Adam Wonus", "title": "Partner",
                                        "source_url": "https://atrium.example/our-team", "why": ""}, exec_results)
    ceo, _ = resolve_web({"name": "Pat Lee", "title": "President and CEO",
                          "source_url": "https://atrium.example/our-team", "why": ""}, exec_results)
    head, _ = resolve_web({"name": "Kim Day", "title": "Director of Leasing",
                           "source_url": "https://atrium.example/our-team", "why": ""}, exec_results)
    _check("resolve_web (Luka 2026-10-12, never C-suite): a Partner and a President/CEO are refused even "
           "when the page names them; the Director of Leasing on the same page is kept",
           partner is None and why_partner == "not a head of leasing or operations (Partner)" and ceo is None
           and (head or {}).get("name") == "Kim Day", failures)

    hint = pointer_extra({"name": "Anne Ficeli", "title": "Director of Leasing"},
                         "Pure Real Estate Management", wrong_person=False)
    hint_wp = pointer_extra({"name": "Marcia Hayward", "title": ""}, "Burton Carol", wrong_person=True)
    _check("pointer_extra: names them, the intro ask, never he/she, draft-only fields, no em dash",
           "Anne Ficeli (Director of Leasing)" in hint and "would they mind introducing us" in hint
           and "pointing you to Anne" in hint and "Never he, she" in hint
           and "auto_send_ok false" in hint and "Does Anne Ficeli run leasing at Pure" in hint
           and "renter question" in hint
           and "—" not in hint and "—" not in hint_wp
           and "sorry for the mix-up" in hint_wp and "Is Marcia Hayward the right person" in hint_wp,
           failures)
    hint_at = pointer_extra({"name": "Kim Day", "title": "Director of Leasing"}, "Atrium Management Company",
                            wrong_person=True)
    _check("pointer_extra: the short company name only (Luka 2026-10-12: 'leasing at Atrium'), "
           "the rule spelled out, never 'Pure Real Estate Management'",
           "leasing at Atrium?" in hint_at and "looks like the person who runs leasing at Atrium." in hint_at
           and 'Call the company "Atrium"' in hint_at and "Pure Real Estate Management" not in hint
           and 'Call the company "Pure"' in hint, failures)
    _check("pointer_extra: never a line about their reply speed (Brittany 2026-10-12: 'appreciate you "
           "getting back to me so fast' to 'Sorry for the delayed response!')",
           REPLY_SPEED_RULE in hint and REPLY_SPEED_RULE in hint_wp and "so fast" not in hint
           and "getting back to me" not in hint, failures)
    _check("label: '<name>, <title> (Attio)' / '(web: <url>)'",
           label(picked) == "Marcia Hayward, Director of Operations (Attio)"
           and label(ok) == "Jane Roe, Vice President of Operations (web: https://atrium.example/team)",
           failures)
    _check("company_facts: Attio's flattened company or the fixture's",
           company_facts({"company": {"name": "Acme", "domains": ["acme.com"],
                                      "employee_range": "11-50"}}) ==
           {"name": "Acme", "domain": "acme.com", "size": "11-50"}
           and company_facts({}, {"company_name": "From Event"}) == {"name": "From Event"}, failures)
    intro = intro_extra("Pure Real Estate Management")
    _check("intro_extra (Luka 2026-10-12: no videos to agents, ask for their manager): 'who runs leasing at "
           "Pure', the short name, never the video, the reply-speed rule, no em dash",
           "who runs leasing at Pure" in intro and "Pure Real Estate" not in intro
           and "Never offer the video" in intro and "never praise their speed" in intro
           and "\u2014" not in intro and intro_extra(None).count("your company") >= 1, failures)
    # Luka, 2026-10-12: "5 step hamburger. intro like 3 bulletin points short. and action oriented
    # final CTA asking them for the intro question. remember needs to be personalized to their role/level"
    marcia = {"name": "Marcia Hayward", "title": "Director of Operations"}
    hints = {"named": pointer_extra(marcia, "Burton Carol Management", wrong_person=True, level="L3",
                                    title="Vice President, Director of Property Operations, Florida"),
             "intro": intro_extra("Pure Real Estate Management", level="L1", title="Leasing Specialist"),
             "wrong": wrong_person_sales_extra("Atrium Management Company", level="L1",
                                               title="Leasing Coordinator")}
    _check("every intro ask is the 5-part hamburger: one intro line, three '- ' bullets opening with a verb, "
           "the ask last; no em dash; never the video",
           all("5-part hamburger" in h and 'Three short bullets that finish that sentence, each line starting with "- "' in h
               and "2 to 3 short lines that lead up to the list" in h and "never a template" in h
               and "5. The last line is the ask:" in h and "never the video" in h and "\u2014" not in h
               for h in hints.values()), failures)
    _check("...the bullets aim at the sender's role and level: an L3 ops head gets the operation, an L1 their "
           "day on the desk; the sender's title is named; each ask matches its case",
           "running the operation" in hints["named"] and "Florida (L3)" in hints["named"]
           and "their day on the leasing desk" in hints["intro"] and "Leasing Specialist (L1)" in hints["intro"]
           and "Leasing Coordinator (L1)" in hints["wrong"]
           and "is Marcia Hayward the one who runs leasing there" in hints["named"]
           and "Never say how you found the name" in hints["named"]
           and "calls across your communities go unanswered after hours" in hints["named"]
           and "calls on your listings come in while you're out on a showing" in hints["intro"]
           and "naming the problem we reached out about" in hints["wrong"]
           and "who runs leasing at Pure, and would they mind" in hints["intro"]
           and "who runs leasing at Atrium? (for that property" in hints["wrong"]
           and hamburger(company="X", level=None, title=None, opening="o", ask="a", intro_shape="i",
                         ask_shape="q", leadup="l", tail="t").count("someone at level L1") == 1, failures)
    seeds = [f"lead{i}@x.com" for i in range(30)]
    _check("not overused (Luka 2026-10-12): the suggested lead-up and lead-in vary across leads (every "
           "variant used over 30 leads), stay the same for one lead, and are marked examples, never a template",
           {_variant(x, LEAD_UPS, "leadup") for x in seeds} == set(LEAD_UPS)
           and {_variant(x, LEAD_INS, "leadin") for x in seeds} == set(LEAD_INS)
           and intro_extra("Pure", seed="a@b.com") == intro_extra("Pure", seed="A@b.com")
           and "Both are examples, never a template" in intro_extra("Pure", seed="a@b.com"), failures)
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--selftest", action="store_true", help="pure checks, no network")
    args = parser.parse_args(argv)
    if args.selftest:
        failures = selftest()
        print(f"\n{len(failures)} failing check(s)" if failures else "\nall pointer checks passed")
        return 1 if failures else 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
