"""
Referral follow-up (Luka, 2026-10-08; decisions.md "Referral follow-up").

4 of the first 8 real replies were auto-replies naming who replaced the
contact, and nobody followed them up. This module is the pure half of the
answer, plus the operator CLI; the live flow (extract, level, rewrite, the
Slack card, Approve) runs inside the reply agent (`reply_agent.Agent`).

- **Who qualifies.** A referral is acted on only when it is a `replacement`
  or a `human_referral`, has an email at the original lead's company
  domain, is not a role mailbox (`ROLE_MAILBOXES`), is not already a
  Smartlead lead, and has not had a card before (one card per referred
  email). A `delegate` (an out-of-office stand-in whose person is coming
  back) and a `generic_inbox` are skipped.
- **Level.** One Exa search ("<name> <company>") gives a title; the title
  maps to L1-L4 through `enrich.target_level`, the same lookup every
  campaign level uses. No title, or none that maps: the card asks Luka for
  the level.
- **Campaigns.** 4 referral campaigns, one per level, every lane mixed
  (Luka: "i dont want refarral openner to skew the numbers for
  campaigns"). Step 1 is `{{ref_subject}}` / `{{ref_body}}`, step 2 four
  days later is a threaded reply `{{ref_bump}}`; the text is per-lead
  custom fields, written by the rewrite and approved on the card.

    python3 -m tools.ingest.referrals campaigns --env dev            # dry: what would be created
    python3 -m tools.ingest.referrals campaigns --env dev --apply    # creates dev-referral/L1..L4
    python3 -m tools.ingest.referrals campaigns --env prod           # prod: dry only from a session
    python3 -m tools.ingest.referrals falsify --campaign-id ID --apply   # the render test
    python3 -m tools.ingest.referrals backfill --lead EMAIL --campaign-id ID   # dry; --apply posts a card
    python3 -m tools.ingest.referrals --selftest
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

from .enrich import target_level
from .provider import Step, Variant
from .smartlead import FOLLOW_UP_PERCENTAGE, html_field

LEVELS = ("L1", "L2", "L3", "L4")
ACT_KINDS = frozenset({"replacement", "human_referral"})
KINDS = ("replacement", "delegate", "generic_inbox", "human_referral")
# Jev answers that make a reply worth reading for a referral.
REFERRAL_JEV_TYPES = frozenset({"left_company", "out_of_office", "referral", "wrong_person"})

# Role and shared mailboxes are never a person to follow up.
ROLE_MAILBOXES = frozenset({
    "info", "office", "admin", "support", "help", "hello", "contact", "contactus",
    "processing", "leasing", "lease", "leases", "rentals", "rent", "sales", "team",
    "service", "services", "customerservice", "customercare", "care", "accounts",
    "accounting", "billing", "ap", "ar", "payables", "receivables", "hr", "jobs",
    "careers", "recruiting", "marketing", "media", "press", "noreply", "no-reply",
    "donotreply", "postmaster", "mailer-daemon", "webmaster", "reception", "front",
    "frontdesk", "maintenance", "workorders", "repairs", "management", "manager",
    "properties", "property", "pm", "residents", "resident", "tenants", "applications",
    "apply", "inquiries", "inquiry", "enquiries", "general", "mail", "email", "it",
    "legal", "compliance", "operations", "ops", "owners", "ownerrelations",
    "feedback", "questions", "frontoffice", "concierge", "corporate", "partnerships",
    "vendors", "notices", "newbusiness",
})

# Luka, 2026-10-09 (Daisey Alvarez, Mayfair: "KINDLY CONTACT THE NEW POINT OF
# CONTACT ... CALL 214.265.7227 OR INFO@MAYFAIRMGT.COM"): a referral that
# points ONLY to a shared or role mailbox, or a phone number, and names no
# person is ignored. No Slack, no draft; one sheet row.
PHONE = re.compile(r"(?<![\w.])(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)")
_ADDRESS = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
# Words that make a "name" a team, a role or a phrase, never a person
# ("the new point of contact", "our leasing team", "the property manager").
NOT_A_NAME = ROLE_MAILBOXES | frozenset({
    "the", "a", "an", "our", "my", "your", "their", "of", "for", "at", "and", "or", "to", "with",
    "any", "all", "new", "current", "main", "primary", "point", "contact", "contacts", "department",
    "dept", "desk", "inbox", "mailbox", "group", "staff", "person", "someone", "somebody",
    "representative", "rep", "agent", "associate", "coordinator", "specialist", "line", "number",
    "phone", "central", "company", "office", "managers", "teams", "representatives",
})

DEV_SENDER = "luka.e@getnairon.com"
CUSTOM_FIELDS = ("ref_subject", "ref_body", "ref_bump")

# Luka, 2026-10-09 ("add opt out line") put this line on every cold email;
# Luka, 2026-10-21 ("lets remove the if its not a fit line in our emails, its
# giving it away") took it off all of them. No email carries it now:
# `without_opt_out` strips any copy the model writes. The reply agent still
# strips it (any quoting, wrapping or apostrophe) from a lead's words before
# its stop-keyword check, since emails sent before 10-21 get quoted back.
OPT_OUT_LINE = "Not a fit? Just reply stop and I won't email again."
_GAP = r"[\s>]+"   # whitespace, line breaks and "> " quote markers between words
OPT_OUT_LINE_RE = re.compile(
    r"(?:not" + _GAP + r"a" + _GAP + r"fit\s*\??" + _GAP + r")?"
    r"just" + _GAP + r"reply" + _GAP + r"stop" + _GAP + r"and" + _GAP + r"i" + _GAP
    + r"won\s*['’]?\s*t" + _GAP + r"e-?mail" + _GAP + r"again\.?",
    re.IGNORECASE)


def without_opt_out(text: str | None) -> str:
    """`text` with the opt-out line taken out (any copy the model wrote).
    No email carries it (Luka, 2026-10-21)."""
    return OPT_OUT_LINE_RE.sub("", str(text or "")).rstrip()


# ──────────────────────────────────────────────────────────────── who qualifies

def _domain(email: str | None) -> str:
    return str(email or "").strip().lower().rpartition("@")[2]


def same_company(email: str | None, original_email: str | None) -> bool:
    """Same domain, or one a subdomain of the other (case-insensitive)."""
    a, b = _domain(email), _domain(original_email)
    return bool(a and b) and (a == b or a.endswith("." + b) or b.endswith("." + a))


def is_role_mailbox(email: str | None) -> bool:
    local = str(email or "").strip().lower().partition("@")[0].split("+", 1)[0].rstrip("0123456789")
    return local.replace(".", "").replace("_", "") in ROLE_MAILBOXES or local in ROLE_MAILBOXES


def person_name(name: str | None) -> bool:
    """A person's name, not a team, a role or a phrase: 'Sarah Lee' yes;
    'new point of contact', 'our leasing team', 'the property manager' no."""
    words = re.findall(r"[a-z]+", str(name or "").lower())
    return any(len(w) > 1 and w not in NOT_A_NAME for w in words)


def points_to_person(ref: dict) -> bool:
    """An extracted referral that names a person or gives a personal
    address (any domain)."""
    email = str(ref.get("email") or "").strip()
    return person_name(ref.get("name")) or ("@" in email and not is_role_mailbox(email))


def generic_only(refs: list, text: str, *, original_email: str | None) -> list[str]:
    """The role mailboxes and phone numbers a reply points to when it points
    ONLY there and names no person (Luka, 2026-10-09): addresses first
    (lower case), then phone numbers. [] when any referral names a person or
    a personal address, when their words carry a personal address the
    extraction did not list (never guess), or when it points nowhere (a
    phone alone, with nobody extracted, may be their own number). `text` is
    their words (`reply_agent.their_words`), never the signature."""
    refs = [r for r in refs or [] if isinstance(r, dict)]
    if any(points_to_person(r) for r in refs):
        return []
    own = str(original_email or "").strip().lower()
    written = [a.lower() for a in _ADDRESS.findall(text or "") if a.lower() != own]
    if any(not is_role_mailbox(a) for a in written):
        return []
    listed = [str(r.get("email")).strip().lower() for r in refs if "@" in str(r.get("email") or "")]
    found = list(dict.fromkeys(listed + written))
    if not refs and not found:
        return []
    phones = list(dict.fromkeys(m.group(0).strip() for m in PHONE.finditer(text or "")))
    return found + phones


def name_from_address(email: str | None) -> str:
    """'dara.vaziri@x' -> 'Dara Vaziri'; one-token locals ('alexandrah')
    give '' (a guess would put a wrong name in an email)."""
    local = str(email or "").partition("@")[0].split("+", 1)[0]
    parts = [p for p in re.split(r"[._-]+", local) if p.isalpha() and len(p) > 1]
    return " ".join(p.capitalize() for p in parts) if len(parts) >= 2 else ""


# Luka, 2026-10-09: only pursue a referral when the person left within the
# last 90 days. Shinel Fairchild's auto-reply ("As of Monday, September 21,
# 2020, I am no longer with Blanton Turner ... contact Debbie Reed") made a
# prod card for someone nobody can find now.
STALE_LEFT_DAYS = 90


def stale_left(left_date, reply_date) -> bool:
    """True when the reply says X left more than `STALE_LEFT_DAYS` days
    before the reply. No date, or one that does not parse: False (today's
    behaviour)."""
    from datetime import date as _date, datetime as _datetime
    try:
        left = _date.fromisoformat(str(left_date or "").strip()[:10])
    except ValueError:
        return False
    when = reply_date.date() if isinstance(reply_date, _datetime) else reply_date
    if not isinstance(when, _date):
        return False
    return (when - left).days > STALE_LEFT_DAYS


def qualify(ref: dict, *, original_email: str) -> str | None:
    """None when this referral is acted on, else the reason it is skipped.
    (Smartlead membership and the one-card dedupe need network/state and
    are checked by the agent after this.)"""
    email = str(ref.get("email") or "").strip().lower()
    if ref.get("kind") not in ACT_KINDS:
        return f"kind {ref.get('kind')}"
    if not email or "@" not in email:
        return "no email"
    if email == str(original_email or "").strip().lower():
        return "the original lead"
    if not same_company(email, original_email):
        return "different company domain"
    if is_role_mailbox(email):
        return "role mailbox"
    return None


# ──────────────────────────────────────────────────────────────── level

_TITLE_SPLIT = re.compile(r"\s+[-–—|·•]\s+|\s*\|\s*")


def title_from_results(results: list[dict], name: str, company: str) -> str:
    """The best job title for `name` out of Exa results: a LinkedIn-style
    result title 'Name - Title - Company | LinkedIn' that names the person,
    first segment that maps to a level wins. '' when none."""
    first = (name or "").split()[0].lower() if name else ""
    last = (name or "").split()[-1].lower() if name else ""
    company_l = (company or "").lower()
    for result in results or []:
        title = str(result.get("title") or "")
        haystack = (title + " " + str(result.get("text") or "")[:400]).lower()
        if first and (first not in haystack or (last and last not in haystack)):
            continue
        for segment in _TITLE_SPLIT.split(title):
            seg = segment.strip()
            low = seg.lower()
            if not seg or low in ("linkedin",) or (first and first in low and last in low) \
                    or (company_l and low == company_l):
                continue
            seg = re.sub(r"\s+at\s+.*$", "", seg, flags=re.I).strip()
            if target_level(seg):
                return seg
    return ""


def level_for(title: str) -> str | None:
    return target_level(title) if title else None


# ──────────────────────────────────────────────────────────────── model contracts

EXTRACT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "referrals": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "name": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                "email": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                "scope": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                "kind": {"type": "string", "enum": list(KINDS)},
            },
            "required": ["name", "email", "scope", "kind"]}},
        "original_left": {"type": "boolean"},
        "return_date": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "left_date": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "automated": {"type": "boolean"},
        "wrong_person_human": {"type": "boolean"},
    },
    "required": ["referrals", "original_left", "return_date", "left_date", "automated",
                 "wrong_person_human"],
}

EXTRACT_INSTRUCTIONS = """Read one email reply to a cold email and list every person or mailbox it points us to instead of the sender.

kind, exactly one per entry:
- replacement: the sender left or no longer handles this, and this named person now does (e.g. "no longer with PMC... for leasing items contact Alexandra Haughey", "direct all future inquiries to dara.vaziri@...").
- delegate: an out-of-office stand-in while the sender is away and coming back (e.g. "I'm out until the 14th, for urgent matters contact Tim").
- generic_inbox: a shared or role mailbox, not a person (info@, processing@, office@, leasing@), or only a phone number or an unnamed "point of contact".
- human_referral: the sender (a person, not an auto-reply) points us to a colleague ("talk to my colleague Sam, she runs leasing").

For each: name (a person's name as written, else null; a team, a role or a phrase like "the new point of contact" or "our leasing team" is null), email (exactly as written, else null), scope (what they handle, e.g. "leasing items", else null). original_left: true when the reply says the sender left the company or the mailbox is no longer monitored. return_date: YYYY-MM-DD when an out-of-office names one, else null. left_date: YYYY-MM-DD, the date the reply says the sender left or stopped (e.g. "As of Monday, September 21, 2020, I am no longer with ..." -> 2020-09-21), only when the reply states it; never guess, else null. automated: true when a machine sent it (an auto-reply, an out-of-office, a "no longer with the company" or "this mailbox is not monitored" notice, an all-caps notice, boilerplate only); false when a person wrote it to us (a greeting, a first-person sentence addressed to us). wrong_person_human: true when a person (not an auto-reply) tells us we have the wrong person: they don't work at that property or company, don't handle this, "you have me confused", "I'm not the right person"; else false. Never invent a name or an address. Return only the JSON object."""

REWRITE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"subject": {"type": "string"}, "body": {"type": "string"},
                   "bump": {"type": "string"}, "reason": {"type": "string"}},
    "required": ["subject", "body", "bump", "reason"],
}

REWRITE_INSTRUCTIONS = """You rewrite one cold email Luka sent to X so it now goes to Y, the person X's reply pointed us to. Write as Luka, following voice.md exactly (no em dashes, short lines, "Best,\\nLuka").

Rules
- Keep the original email's offer, its listing or property detail and any link it used, but write it problem first (Luka, 2026-10-12: "lead with the problem. then offer our solution. just telling them a solution isnt good enough ... the problem should be perosna specific, not generic"): after the opening line, Y's own problem, the one a person in Y's seat has (the sales playbook's "Problem first, by persona", by Y's title and level; tied to the listing when the original names one), in one plain line or as a question; then what we do about it; then the ask. Keep the original's ask unless it only restates the problem; then end on one clear ask.
- Y at L1 or L2 (leasing agents, leasing managers): never offer the video, in the body or the bump (Luka, 2026-10-12: "we dont want to send videos to agents"); the bump asks who runs leasing there, their manager.
- Open the body with exactly "<Y first name>, <X full name> suggested I reach out to you" (both names are given in the user message), then, when X's reply says what Y handles, "about <that> at <company>". Good: "Alexandra, Sharee Covington suggested I reach out to you about leasing at PMC." (Luka, 2026-10-08.)
- Never mention an auto-reply, an out-of-office, a mailbox, that X left or is "no longer with" the company, or how we found Y. Just the suggestion, then the email.
- Fit Y's role and level. Never explain their business to them.
- subject: short, lowercase-friendly, like the original's subject; never "Re:".
- body: the full first email, plain text, line breaks as newlines, ending with "Best,\\nLuka".
- bump: 1 or 2 short lines sent 4 days later in the same thread if Y doesn't reply, ending with "Best,\\nLuka". No "just checking in", no "bumping this".
- Never write an opt-out or unsubscribe line, even if the original email has one: the first email gets it after "Best,\\nLuka" for you; the bump never has one.
- Never write a time, a price, a number or a link that is not in the original email or the context pack. No placeholders.
- reason: one short line on what you changed and why.
Return only the JSON object."""


# Luka, 2026-10-08: the referral email never says how we got to Y.
REWRITE_FORBIDDEN = re.compile(
    r"(?i)auto[- ]?(matic )?repl|out[- ]of[- ]office|\booo\b|no longer (with|at|employed|works?)"
    r"|(has|have|had) left\b|\bleft (the company|the firm|the team)|\bmailbox|"
    r"moved on from|away from (the|my|their) office|on (vacation|leave)\b")


def opening_for(y_name: str, x_name: str) -> str:
    """'Alexandra, Sharee Covington suggested I reach out to you'."""
    y_first = (str(y_name or "").split() or [""])[0]
    return f"{y_first}, {str(x_name or '').strip()} suggested I reach out to you".strip(", ")


def rewrite_text_problems(body: str, bump: str, *, opening: str) -> list[str]:
    """The referral-only checks: the opening Luka asked for, and no word of
    the auto-reply (reply_agent adds the general text guards)."""
    problems = []
    if opening and not str(body or "").strip().lower().startswith(opening.lower()):
        problems.append(f'email: must open with "{opening}"')
    for label, text in (("email", body), ("bump", bump)):
        if REWRITE_FORBIDDEN.search(str(text or "")):
            problems.append(f"{label}: mentions the auto-reply or that X left; regenerate")
    return problems


# ──────────────────────────────────────────────────────────────── campaigns

def campaign_names(env: str) -> dict[str, str]:
    prefix = "dev-referral/" if env == "dev" else "referral/Leasing/"
    return {lvl: f"{prefix}{lvl}" for lvl in LEVELS}


def sequence() -> list[Step]:
    """Step 1: the rewrite. Step 2, four days later, a threaded reply (empty
    subject) with the bump. Our after-semantics: [4, 0]; Smartlead's
    before-delays become [0, 4] inside `SmartleadProvider`."""
    return [Step(delay_after_days=4, variants=(Variant("{{ref_subject}}", "{{ref_body}}"),)),
            Step(delay_after_days=0, variants=(Variant("", "{{ref_bump}}"),))]


def campaign_config(env: str, *, senders: list[str]) -> dict:
    settings = {"send_as_plain_text": True,
                "track_settings": ["DONT_EMAIL_OPEN", "DONT_LINK_CLICK"],
                "stop_lead_settings": "REPLY_TO_AN_EMAIL",
                "follow_up_percentage": FOLLOW_UP_PERCENTAGE}
    if env == "dev":
        schedule = {"timezone": "Etc/GMT", "days_of_the_week": [0, 1, 2, 3, 4, 5, 6],
                    "start_hour": "00:00", "end_hour": "23:59",
                    "min_time_btw_emails": 3, "max_new_leads_per_day": 50}
    else:
        # Like the live campaigns (campaign_reconcile.build_smartlead_config):
        # Mon-Fri 09:00-18:00 America/Detroit, 12 min gap, ESP matching on.
        from .smartlead import SMARTLEAD_WEEKDAYS_MON_FRI
        settings["enable_ai_esp_matching"] = True
        schedule = {"timezone": "America/Detroit",
                    "days_of_the_week": list(SMARTLEAD_WEEKDAYS_MON_FRI),
                    "start_hour": "09:00", "end_hour": "18:00",
                    "min_time_btw_emails": 12, "max_new_leads_per_day": 10000}
    return {"steps": sequence(), "settings": settings, "schedule": schedule,
            "senders": list(senders)}


def prod_senders(provider) -> list[str]:
    """The live sending pool, by the one rule every campaign uses
    (`instantly_setup.active_pool` -> `fleet.smartlead_pool`)."""
    from .fleet import load_config
    from .instantly_setup import active_pool
    accounts = provider.accounts(warmup_stats=True)
    warmup = {email: (getattr(acct, "raw", None) or {}).get("warmup_stats") or {}
              for email, acct in accounts.items()}
    emails, _exclusions = active_pool(accounts, provider_name="smartlead", warmup=warmup,
                                      config=load_config(), require_signature=False)
    return emails


def to_field(text: str, fmt: str) -> str:
    """A custom-field value. Render test 2026-10-08 (dev-referral/L2, read in
    Gmail via InboxKit): both formats arrive with the same, correct
    text/plain part (paragraphs and line breaks kept, nothing escaped).
    `html` (the default): <p> per paragraph, <br> per line, & and < escaped;
    Smartlead pastes the value into the HTML part as-is, so it stays
    well-formed. `text`: raw newlines, which Smartlead turns into <br> but
    leaves & and < raw in the HTML part (a "<b" in the text would open a
    tag).

    DS-4: the `html` branch delegates to `smartlead.html_field` (byte for
    byte what used to be written here inline) so the referral per-lead
    path and the sales hook x magnet per-lead path (`smartlead.lead_body`'s
    `HTML_CUSTOM_FIELDS` conversion) share the one implementation."""
    if fmt == "text":
        return str(text or "")
    return html_field(text)


# ──────────────────────────────────────────────────────────────── Attio (prod)

# ──────────────────────────────────────────────── the LinkedIn title lookup

LOOKUP_MAX_ITEMS = 5
LOOKUP_CAP_USD = 0.05


def finder_modules():
    """tools/finder's Apify client, pulls and models: `tools.finder` locally,
    the top-level `finder` package the deploy zips ship beside `ingest`."""
    try:
        from ..finder import apify, budget, models, pulls
    except (ImportError, ValueError):
        import finder.apify as apify  # type: ignore[no-redef]
        import finder.budget as budget  # type: ignore[no-redef]
        import finder.models as models  # type: ignore[no-redef]
        import finder.pulls as pulls  # type: ignore[no-redef]
    return apify, budget, models, pulls


def _finder_config() -> dict:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "finder", "config.json")
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        pass
    return {"persona_pulls": {"actor": "harvestapi~linkedin-company-employees"},
            "unit_cost_usd": {"persona_profile": 0.004, "persona_pull_run": 0.01}}


def _name_key(first: str | None, last: str | None) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", f"{first or ''} {last or ''}".casefold()))


def linkedin_title(apify, *, name: str, company_name: str, company_linkedin: str | None,
                   config: dict | None = None) -> dict:
    """One named person at a known company, through the people finder's
    LinkedIn source (`harvestapi~linkedin-company-employees`, the company's
    page + `searchQuery` = the name, Short profiles, at most 5). The title
    is taken only when the name matches and the position is at this company
    (`finder.pulls._choose_position`, the finder's own rule). Budget-guarded
    (`finder.budget.Budget`, $0.05 a lookup); the cost is returned either
    way: Apify's usage, or the finder's unit-cost estimate when that is
    higher (a run's usage is often still 0 when it ends)."""
    out = {"title": "", "status": "skipped", "usd": 0.0, "items": 0}
    if apify is None:
        out["status"] = "no APIFY_TOKEN"
        return out
    if not (name and company_linkedin):
        out["status"] = "no company LinkedIn page"
        return out
    _apify, budget_mod, models, pulls = finder_modules()
    config = config or _finder_config()
    unit = config.get("unit_cost_usd") or {}
    budget = budget_mod.Budget(LOOKUP_CAP_USD, unit)
    est = LOOKUP_MAX_ITEMS * unit.get("persona_profile", 0.004) + unit.get("persona_pull_run", 0.01)
    if est > budget.cap_usd:
        out["status"] = "budget"
        return out
    actor = (config.get("persona_pulls") or {}).get("actor") or "harvestapi~linkedin-company-employees"
    try:
        run = apify.run_actor(actor, {"companies": [company_linkedin], "searchQuery": name,
                                      "profileScraperMode": "Short ($4 per 1k)",
                                      "companyBatchMode": "one_by_one",
                                      "maxItems": LOOKUP_MAX_ITEMS,
                                      "maxItemsPerCompany": LOOKUP_MAX_ITEMS}, timeout_s=240)
    except Exception as e:  # a transport failure is a miss, never a crash
        out["status"] = f"error {type(e).__name__}"
        return out
    items = [i for i in (run.items or []) if isinstance(i, dict)]
    usd = max(float(run.usd or 0.0), len(items) * unit.get("persona_profile", 0.004)
              + unit.get("persona_pull_run", 0.01))
    budget.charge("persona_profile", usd=usd)
    out.update(status=str(run.status), usd=round(budget.spent_usd, 4), items=len(items))
    if run.status != "SUCCEEDED":
        return out
    wanted = _name_key(*(name.split(" ", 1) + [""])[:2])
    account = models.Account(record_id="", name=company_name or "", domain="",
                             linkedin=company_linkedin, employee_range=None, sub_niche=[],
                             sweep_state=None, catch_all=None, email_convention=None)
    rejected = []
    for item in items:
        who = " ".join(str(item.get(k) or "").strip() for k in ("firstName", "lastName")).strip()
        positions = [p for p in (item.get("currentPositions") or []) if isinstance(p, dict)]
        if _name_key(item.get("firstName"), item.get("lastName")) != wanted:
            rejected.append({"name": who, "why": "name differs"})
            continue
        if not positions:
            rejected.append({"name": who, "why": "no current position"})
            continue
        position, at_company = pulls._choose_position(account, positions)
        if not at_company:
            # The finder's rule wants the page slug or the exact name; the
            # position often has neither URL nor id ("PMC Property Group,
            # Inc" vs Attio's "PMC Property Group Apartments", 2026-10-08).
            close = [p for p in positions if company_matches(p.get("companyName"), company_name)]
            if close:
                position, at_company = close[0], True
        if at_company and position.get("title"):
            out.update(title=str(position["title"]).strip(), status="found")
            return out
        rejected.append({"name": who, "title": position.get("title"),
                         "company": position.get("companyName"),
                         "why": "position not at this company" if not at_company else "no title"})
    out.update(status="no match", rejected=rejected[:LOOKUP_MAX_ITEMS])
    return out


# Legal and building words two spellings of one company differ by.
_COMPANY_NOISE = frozenset({"inc", "llc", "corp", "corporation", "co", "ltd", "lp", "llp", "pllc",
                            "the", "company", "apartments", "apartment"})


def company_matches(a: str | None, b: str | None) -> bool:
    """Two company names for the same firm: their word sets, without legal
    suffixes and "Apartments", are equal or one contains the other ("PMC
    Property Group, Inc" ~ "PMC Property Group Apartments")."""
    ta = set(re.findall(r"[a-z0-9]+", str(a or "").casefold())) - _COMPANY_NOISE
    tb = set(re.findall(r"[a-z0-9]+", str(b or "").casefold())) - _COMPANY_NOISE
    return bool(ta) and bool(tb) and (ta <= tb or tb <= ta)


# ───────────────────────────────────────────── banking Y on Approve (Attio)

def bank_referral(attio, rec: dict, *, campaign_id: str, campaign_name: str,
                  smartlead_lead_id: str | None, today: str, previous: dict | None = None,
                  magnet_ref: dict | None = None) -> dict:
    """On Approve (REFERRAL_ATTIO_WRITES=on): Y goes into Attio through the
    batch pipeline's own banking code (`resolve.Resolver` by email first,
    then `write.Writer.write_row`, fill-blank merges), linked to X's company
    record, with title, seniority, role and level from `enrich`; Y's
    campaign_enrollment exactly like dispatch writes one (provider
    smartlead, smartlead_campaign_id, smartlead_lead_id, Active), so
    email_sent and replies resolve; and a note on Y and on X. Existing
    options only (found_via is free text). Idempotent: Y resolved by email,
    the enrollment looked up before it is created, notes already posted
    (`previous`) are skipped.

    `magnet_ref` (F16.10, CONTEXT.md §3.14): when a referral card comes
    from a thread that has one (W6's call site resolves it from the
    thread's own `magnet_ref` and passes it here; this module never reads
    S3 or a thread file itself), X's `hook_id`, `magnet_id` and
    `config_version` are copied onto Y's freshly created enrollment —
    never onto one that already existed (`existing`, above), since those
    three are DS-2's create-only Attio fields and an existing enrollment
    was created (with or without them) by whatever pushed it first. A
    missing or incomplete `magnet_ref` (any of the three keys absent or
    blank) carries nothing; it is never an error, since most referrals
    come from a plain reply, not a magnet thread."""
    from . import enrich
    from .attio import Attio
    from .normalize import Row
    from .resolve import Resolver
    from .write import Writer
    previous = previous or {}
    done: dict = {"y_person": None, "y_created": False, "company_id": None, "enrollment": None,
                  "enrollment_created": False, "notes": list(previous.get("notes") or [])}
    y_email = str(rec.get("y_email") or "").strip().lower()
    first, last = str(rec.get("first_name") or "").strip(), str(rec.get("last_name") or "").strip()
    full = " ".join(p for p in (first, last) if p) or str(rec.get("y_name") or "").strip()
    domain = y_email.rsplit("@", 1)[-1] if "@" in y_email else None
    title = str(rec.get("title") or "").strip() or None
    cls = enrich.classify(title)
    level = rec.get("level") if rec.get("level") in LEVELS else enrich.target_level(title)
    row = Row(source_index=0, raw={"source": "referral"}, name=full or None,
              first_name=first or None, last_name=last or None, email=y_email or None,
              job_title=title, seniority=cls.seniority, role_type=cls.role_type,
              target_level=level, company_name=rec.get("company") or None,
              company_domain=domain, found_via="referral")
    resolver = Resolver(attio)
    company = None
    if rec.get("company_id"):
        company = attio.by_ids("companies", [rec["company_id"]]).get(rec["company_id"])
    if company is None and domain:
        company = resolver.company(domain, row.company_name).record
    elif company is not None and domain:
        # Y's email domain is X's company here, for the resolver's name tier.
        resolver.remember_company(domain, company)
    row.company_record = company
    found = resolver.person(email=row.email, name=row.name, company_domain=domain)
    if found.needs_review and found.matched_by == "name_domain" and row.name and domain:
        # Not by email, but a same-name person at X's company (the finder
        # banks people without emails). The pipeline's own name + company
        # rule for name-identity rows decides: exactly one such person, no
        # conflicting LinkedIn -> it is Y, and Y's email is added to them.
        by_name = resolver.person(name=row.name, company_domain=domain, name_match=True)
        if by_name.matched_by == "name_company" and not by_name.needs_review:
            found = by_name
            done["adopted_by_name"] = Attio.record_id(by_name.record)
    row.person_record = found.record
    if found.needs_review:
        # The pipeline's rule: a name-only hit is never merged. Reported,
        # nothing written for Y (the enrollment and Y's note need a record).
        row.review_reason = found.reason
        done["review"] = found.reason
    done["y_created"] = found.record is None and not found.needs_review
    writer = Writer(attio, resolver, source_batch="")
    company, person = writer.write_row(row)
    if writer.last_error:
        done["error"] = writer.last_error
    done["company_id"] = Attio.record_id(company) if company else None
    pid = Attio.record_id(person) if person else None
    done["y_person"] = pid
    if pid and campaign_id:
        existing = [e for e in attio.referencing("campaign_enrollments", "person", [pid])
                    if str(Attio.value(e, "smartlead_campaign_id") or "") == str(campaign_id)]
        if existing:
            done["enrollment"] = Attio.record_id(existing[0])
        else:
            ref_ids = {k: str(magnet_ref[k]) for k in ("hook_id", "magnet_id", "config_version")
                      if magnet_ref and str(magnet_ref.get(k) or "").strip()}
            created = attio.create("campaign_enrollments", {
                "name": f"{full or y_email} \u2014 {campaign_name or campaign_id}",
                "person": [{"target_object": "people", "target_record_id": pid}],
                **({"company": [{"target_object": "companies", "target_record_id": done["company_id"]}]}
                   if done["company_id"] else {}),
                "campaign_name": campaign_name or str(campaign_id),
                "smartlead_campaign_id": str(campaign_id),
                **({"smartlead_lead_id": str(smartlead_lead_id)} if smartlead_lead_id else {}),
                "provider": "smartlead", "enrolled_date": today, "outcome": "Active",
                "channel": "Email", **ref_ids})
            done["enrollment"] = Attio.record_id(created["data"]) if created else None
            done["enrollment_created"] = bool(created)
    x = rec.get("x_name") or rec.get("x_email")
    line = f"Referred by {x} ({rec.get('x_email')}), scope: {rec.get('scope') or 'not stated'}"
    notes = []
    if pid:
        notes.append((pid, f"Referred by {x}",
                      f"{line}. Source: referral (found_via). Queued in "
                      f"{campaign_name or campaign_id} on {today}."))
    if rec.get("person_id"):
        notes.append((rec["person_id"], f"Referred {full or y_email}",
                      f"{line}: {full or y_email} ({y_email}), queued in "
                      f"{campaign_name or campaign_id} on {today}."))
    for parent, title_, content in notes:
        if parent in done["notes"]:
            continue
        if attio.dry_run:
            attio.writes_skipped += 1
            continue
        attio._request("POST", "/notes", {"data": {
            "parent_object": "people", "parent_record_id": parent, "title": title_,
            "format": "plaintext", "content": content}})
        done["notes"].append(parent)
    return done


def attio_writes(attio, rec: dict, *, today: str) -> dict:
    """Prod only, on Approve, behind REFERRAL_ATTIO_WRITES=on. Attio selects
    are create-only (tools/ingest/CLAUDE.md), and there is no "left the
    company" option on people (`contact_status` has none), so this mints
    nothing: Y is created with existing attributes only (name components,
    email, job_title, company reference, target_level L1-L4) unless an Attio
    person already holds the address, and the story goes into two notes, one
    on Y and one on X. Returns what it did."""
    done: dict = {"y_person": None, "y_created": False, "notes": []}
    y_email = str(rec.get("y_email") or "").strip().lower()
    existing = attio.resolve_by("people", "email_addresses", y_email)
    if existing:
        done["y_person"] = existing["id"]["record_id"]
    else:
        values: dict = {"email_addresses": [y_email]}
        first, last = rec.get("first_name") or "", rec.get("last_name") or ""
        if first:
            values["name"] = [{"first_name": first, "last_name": last,
                               "full_name": " ".join(p for p in (first, last) if p)}]
        if rec.get("title"):
            values["job_title"] = rec["title"]
        if rec.get("level") in LEVELS:
            values["target_level"] = rec["level"]
        if rec.get("company_id"):
            values["company"] = [{"target_object": "companies",
                                  "target_record_id": rec["company_id"]}]
        created = attio.create("people", values)
        done["y_person"] = ((created or {}).get("data") or {}).get("id", {}).get("record_id")
        done["y_created"] = True
    x = rec.get("x_name") or rec.get("x_email")
    y = rec.get("y_name") or rec.get("y_email")
    notes = []
    if done["y_person"]:
        notes.append((done["y_person"], f"Referral from {x}",
                      f"{today}: {x} ({rec.get('x_email')}) "
                      f"{'left ' + str(rec.get('company')) if rec.get('original_left') else 'pointed us to ' + str(y)}"
                      f"; their reply named {y}"
                      f"{' for ' + str(rec['scope']) if rec.get('scope') else ''}. Queued in "
                      f"{rec.get('campaign_name')} (rewrite of {rec.get('original_campaign')})."))
    if rec.get("person_id"):
        notes.append((rec["person_id"], "Left the company" if rec.get("original_left") else "Referred us",
                      f"{today}: {'auto-reply says ' + str(x) + ' left ' + str(rec.get('company')) if rec.get('original_left') else str(x) + ' referred us'}"
                      f"; replacement contact {y} ({rec.get('y_email')}) queued in "
                      f"{rec.get('campaign_name')}."))
    for parent, title, content in notes:
        if attio.dry_run:
            attio.writes_skipped += 1
            continue
        attio._request("POST", "/notes", {"data": {
            "parent_object": "people", "parent_record_id": parent, "title": title,
            "format": "plaintext", "content": content}})
        done["notes"].append(parent)
    return done


# ──────────────────────────────────────────────────────────────── CLI

def _provider(dry_run: bool):
    from .smartlead import SmartleadProvider
    return SmartleadProvider(dry_run=dry_run)


def cmd_campaigns(args) -> int:
    if args.env == "prod" and args.apply and not os.environ.get("REFERRAL_PROD_GO"):
        print("refusing: prod referral campaigns are created only with REFERRAL_PROD_GO=1 "
              "(Luka's go, runbook step)", file=sys.stderr)
        return 1
    provider = _provider(dry_run=not args.apply)
    existing = {c.name: c.id for c in provider.campaigns()}
    senders = [DEV_SENDER] if args.env == "dev" else prod_senders(provider)
    config = campaign_config(args.env, senders=senders)
    out = {}
    for level, name in campaign_names(args.env).items():
        if name in existing:
            print(f"{name}: exists ({existing[name]}), left as is")
            out[level] = existing[name]
            continue
        if not args.apply:
            print(f"{name}: would create · {len(senders)} sender(s) · schedule "
                  f"{config['schedule']['timezone']} {config['schedule']['start_hour']}-"
                  f"{config['schedule']['end_hour']} days {config['schedule']['days_of_the_week']}")
            continue
        campaign = provider.create_campaign(name, config)
        print(f"{name}: created {campaign.id}")
        out[level] = campaign.id
    if out:
        print("REFERRAL_CAMPAIGNS_JSON=" + json.dumps(out, sort_keys=True))
    return 0


def cmd_falsify(args) -> int:
    """The hand render test: two leads into one referral campaign, the same
    multi-line text as raw newlines (`+refN`) and as <p>/<br> HTML
    (`+refN+1`), then start the campaign. Read both in the inbox."""
    base = args.to.partition("@")
    body = ("Hi there,\n\nLine one of paragraph one.\nLine two, same paragraph & a < sign.\n\n"
            "Paragraph two, it's got an apostrophe and a link: https://cal.com/team/nairon-ai/"
            "nairon-demo-call\n\nBest,\nLuka")
    bump = "Short bump line one.\nLine two.\n\nBest,\nLuka"
    body, bump = without_opt_out(body), without_opt_out(bump)
    provider = _provider(dry_run=not args.apply)
    results = []
    for n, fmt in ((args.n, "text"), (args.n + 1, "html")):
        email = f"{base[0]}+ref{n}@{base[2]}"
        lead = {"email": email, "first_name": "Render", "last_name": f"Test{n}",
                "company_name": "Dev Test Realty",
                "custom_variables": {"ref_subject": f"render test {n} ({fmt})",
                                     "ref_body": to_field(body, fmt),
                                     "ref_bump": to_field(bump, fmt)}}
        ok = provider.add_lead(args.campaign_id, lead)
        results.append((email, fmt, ok))
        print(f"{email}: {fmt} format, add_lead {'ok' if ok else 'REFUSED'}")
    if args.apply:
        provider.activate(args.campaign_id)
        print(f"campaign {args.campaign_id} started")
    return 0 if all(ok for *_, ok in results) else 1


def cmd_backfill(args) -> int:
    """Prepared, NOT run (Luka: no action on existing leads until he says).
    For each past reply: read X's latest REPLY from Smartlead, build the
    hand-off event the reply agent would have got, and (with --apply)
    invoke the reply-agent Lambda with kind "referral" so the card, the
    dedupe and the later Approve all live in the Lambda's own S3 state.
    Dry: prints what it would hand over (ids and the reply, no keys)."""
    import subprocess
    import tempfile
    from .smartlead import SmartleadProvider, _lead_row_from_response
    provider = SmartleadProvider(dry_run=True)
    events = []
    for lead_email in args.lead:
        row = _lead_row_from_response(provider._request("GET", "/leads/", params={"email": lead_email}))
        if not row:
            print(f"{lead_email}: not a Smartlead lead, skipped")
            continue
        found = None
        for cid in sorted(provider.campaigns_holding([lead_email]).get(lead_email.lower(), set())):
            hist = provider._request("GET", f"/campaigns/{cid}/leads/{row['id']}/message-history")
            items = hist.get("history") if isinstance(hist, dict) else hist
            replies = [h for h in items or [] if str(h.get("type")).upper() == "REPLY"]
            if replies:
                found = (cid, max(replies, key=lambda h: str(h.get("time"))))
                break
        if not found:
            print(f"{lead_email}: no REPLY in any of its campaigns, skipped")
            continue
        cid, reply = found
        name = " ".join(p for p in (row.get("first_name"), row.get("last_name")) if p)
        events.append({"lead_email": lead_email.lower(), "lead_name": name,
                       "company_name": row.get("company_name"), "campaign_id": str(cid),
                       "reply_raw": reply.get("email_body"), "reply_time": reply.get("time"),
                       "reply_class": {"type": "left_company", "confidence": 1.0},
                       "smartlead": {"lead_id": str(row["id"]), "message_id": reply.get("message_id"),
                                     "stats_id": reply.get("stats_id")}})
        print(f"{lead_email}: campaign {cid}, reply {reply.get('time')} -> "
              f"{'invoke ' + args.function if args.apply else 'would invoke ' + args.function}")
    if not args.apply:
        return 0
    for ev in events:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"kind": "referral", "event": ev}, f)
        subprocess.run(["aws", "lambda", "invoke", "--function-name", args.function,
                        "--invocation-type", "Event", "--cli-binary-format", "raw-in-base64-out",
                        "--payload", f"file://{f.name}", os.devnull], check=True)
        os.unlink(f.name)
    return 0


def cmd_refresh_cards(args) -> int:
    """PENDING referral cards with no title: the lookup again (LinkedIn,
    then Exa), in the reply-agent Lambda. Dry unless --apply (a dry run
    still pays the lookups, ~$0.03 each); idempotent."""
    args.kind = "refresh_cards"
    return cmd_rebuild_cards(args)


def cmd_rebuild_cards(args) -> int:
    """Old single-message PENDING referral cards -> the compact layout, in
    place (a 2-line parent + the email card in its thread). Runs inside the
    reply-agent Lambda (its S3 state and Slack token): one synchronous
    invoke, kind "rebuild_cards". Dry unless --apply; idempotent."""
    import subprocess
    import tempfile
    function = "gtm-reply-agent" if args.env == "prod" else "gtm-reply-agent-dev"
    with tempfile.TemporaryDirectory() as tmp:
        payload, out = os.path.join(tmp, "in.json"), os.path.join(tmp, "out.json")
        with open(payload, "w") as f:
            json.dump({"kind": getattr(args, "kind", "rebuild_cards"), "apply": bool(args.apply)}, f)
        subprocess.run(["aws", "lambda", "invoke", "--function-name", function,
                        "--cli-binary-format", "raw-in-base64-out", "--payload", f"file://{payload}",
                        out], check=True, stdout=subprocess.DEVNULL)
        result = json.load(open(out))
    for card in (result or {}).get("cards") or []:
        found = (f", title {card.get('title')!r} via {card.get('source')} -> {card.get('level')}"
                 if "title" in card else "")
        print(f"{card.get('y_email')}: {card.get('action')} (status {card.get('status')}"
              + (f", ts {card.get('ts')}" if card.get("ts") else "")
              + (f", thread card {card['detail_ts']}" if card.get("detail_ts") else "") + found + ")")
    if not (result or {}).get("ok"):
        print(f"failed: {result}")
        return 1
    print(f"{function}: " + ("applied" if args.apply else "dry run, nothing changed"))
    return 0


def cmd_rewrite_card(args) -> int:
    """A PENDING referral card's email written again under today's rules
    (Luka, 2026-10-12: problem first, persona-specific), in the reply-agent
    Lambda; `--title` corrects Y's title (and level). Dry prints the new
    text only; --apply updates the card in place for Luka's Approve."""
    import subprocess
    import tempfile
    function = "gtm-reply-agent" if args.env == "prod" else "gtm-reply-agent-dev"
    with tempfile.TemporaryDirectory() as tmp:
        payload, out = os.path.join(tmp, "in.json"), os.path.join(tmp, "out.json")
        with open(payload, "w") as f:
            json.dump({"kind": "rewrite_card", "y_email": args.y, "title": args.title,
                       "apply": bool(args.apply)}, f)
        subprocess.run(["aws", "lambda", "invoke", "--function-name", function,
                        "--cli-binary-format", "raw-in-base64-out", "--payload", f"file://{payload}",
                        out], check=True, stdout=subprocess.DEVNULL)
        result = json.load(open(out))
    if not (result or {}).get("ok"):
        print(f"failed: {result}")
        return 1
    print(f"{result.get('y_email')}: {result.get('action')} · title {result.get('title')!r} · "
          f"{result.get('level')} -> {result.get('campaign_name')}")
    print(f"subject: {result.get('subject')}\n\n{result.get('body')}\n\n--- bump ---\n{result.get('bump')}")
    if result.get("problems"):
        print("checks failed: " + "; ".join(result["problems"]))
    print(f"{function}: " + ("card updated" if args.apply else "dry run, nothing changed"))
    return 0


# The real referrals in the first 8 prod replies ("Replies" tab). Only PMC
# came from a sales campaign; TAM (podcast) and Stellar (content) are
# personal lanes, which REFERRAL_LANES (default "sales", Luka 2026-10-08)
# never follows up, so they are left out.
BACKFILL_LEADS = ("shareec@pmcpropertygroup.com",)


def selftest() -> list[str]:
    failures: list[str] = []

    def check(label: str, cond: bool) -> None:
        print(f"  {'PASS' if cond else 'FAIL'}  {label}")
        if not cond:
            failures.append(label)

    pmc = "Sharee.Smith@PMCPropertyGroup.com"
    check("PMC replacement at the same domain (case-insensitive) is acted on",
          qualify({"kind": "replacement", "email": "AlexandraH@PMCPropertyGroup.com"},
                  original_email=pmc) is None)
    check("TAM 'direct all future inquiries to dara.vaziri@' is acted on, name from address",
          qualify({"kind": "replacement", "email": "dara.vaziri@tamresidential.com"},
                  original_email="ann@tamresidential.com") is None
          and name_from_address("dara.vaziri@tamresidential.com") == "Dara Vaziri")
    check("Burkely OOO stand-in (delegate) is skipped",
          qualify({"kind": "delegate", "email": "tim@burkely.com"},
                  original_email="x@burkely.com") == "kind delegate")
    check("Bay processing@ is a role mailbox, skipped",
          qualify({"kind": "replacement", "email": "processing@baymgmtgroup.com"},
                  original_email="x@baymgmtgroup.com") == "role mailbox"
          and is_role_mailbox("Leasing@x.com") and is_role_mailbox("front.desk@x.com")
          and not is_role_mailbox("alexandrah@x.com"))
    # Generic inbox only (Luka, 2026-10-09, Daisey Alvarez at Mayfair): ignored.
    daisey = ("KINDLY CONTACT THE NEW POINT OF CONTACT WITH ANY QUESTIONS OR FEEDBACK, CALL "
              "214.265.7227 OR INFO@MAYFAIRMGT.COM.\n\nTHANK YOU. Confidentiality Notice: ...")
    d_mail = "daisey.alvarez@mayfairmgt.com"
    check("role mailboxes: info@, office@, leasing@, contact@, hello@, admin@, support@, team@, "
          "sales@, inquiries@ (any case, any domain, a trailing digit too)",
          all(is_role_mailbox(f"{w}@acme.com") for w in (
              "INFO", "office", "leasing", "contact", "hello", "admin", "support", "team", "sales",
              "inquiries", "info2"))
          and not is_role_mailbox("sarah.lee@acme.com"))
    check("person_name: 'Sarah Lee', 'Tim' yes; 'new point of contact', 'our leasing team', "
          "'the property manager' no",
          person_name("Sarah Lee") and person_name("Tim") and not person_name("new point of contact")
          and not person_name("our leasing team") and not person_name("The Property Manager")
          and not person_name(None))
    check("Daisey's notice (info@ + a phone, no name) is generic only, however the model labels it",
          generic_only([{"name": None, "email": "INFO@MAYFAIRMGT.COM", "scope": "questions",
                         "kind": "generic_inbox"}], daisey, original_email=d_mail)
          == ["info@mayfairmgt.com", "214.265.7227"]
          and generic_only([{"name": "new point of contact", "email": "INFO@MAYFAIRMGT.COM",
                             "scope": None, "kind": "replacement"}], daisey, original_email=d_mail)
          == ["info@mayfairmgt.com", "214.265.7227"]
          and generic_only([], daisey, original_email=d_mail) == ["info@mayfairmgt.com", "214.265.7227"])
    check("'our leasing team at leasing@acme.com' is generic only; a phone with an unnamed contact too",
          generic_only([{"name": None, "email": "leasing@acme.com", "scope": "leasing",
                         "kind": "generic_inbox"}], "Please reach out to our leasing team at leasing@acme.com",
                       original_email="pat@acme.com") == ["leasing@acme.com"]
          and generic_only([{"name": None, "email": None, "scope": None, "kind": "generic_inbox"}],
                           "Please call the office at (214) 265-7227.", original_email="pat@acme.com")
          == ["(214) 265-7227"])
    check("a named person, a personal address, or nobody at all is never generic only",
          generic_only([{"name": "Sarah Lee", "email": None, "scope": "leasing", "kind": "human_referral"}],
                       "Talk to Sarah Lee, she handles leasing", original_email="pat@acme.com") == []
          and generic_only([{"name": None, "email": "sarah.lee@acme.com", "scope": None,
                             "kind": "human_referral"}], "Contact sarah.lee@acme.com",
                           original_email="pat@acme.com") == []
          and generic_only([{"name": "Sarah Lee", "email": None, "scope": None, "kind": "human_referral"},
                            {"name": None, "email": "info@acme.com", "scope": None, "kind": "generic_inbox"}],
                           "Sarah Lee or info@acme.com", original_email="pat@acme.com") == []
          and generic_only([{"name": None, "email": "info@acme.com", "scope": None, "kind": "generic_inbox"}],
                           "info@acme.com or sam.reed@acme.com", original_email="pat@acme.com") == []
          and generic_only([], "Call me at 214-555-1234.", original_email="pat@acme.com") == [])
    check("another company's domain is skipped",
          qualify({"kind": "replacement", "email": "a@other.com"}, original_email=pmc)
          == "different company domain")
    check("a one-token local part gives no guessed name", name_from_address("alexandrah@x.com") == "")
    check("plus-address test inboxes share the base domain",
          qualify({"kind": "replacement", "email": "lukaeric+ref9@naironapp.com"},
                  original_email="lukaeric+t5@naironapp.com") is None)
    results = [{"title": "Alexandra Haughey - Leasing Manager - PMC Property Group | LinkedIn"},
               {"title": "PMC Property Group | Apartments"}]
    title = title_from_results(results, "Alexandra Haughey", "PMC Property Group")
    check("title from a LinkedIn-style Exa result, mapped with enrich.target_level",
          title == "Leasing Manager" and level_for(title) == "L2")
    check("a result about someone else gives no title",
          title_from_results([{"title": "John Doe - CEO - PMC | LinkedIn"}],
                             "Alexandra Haughey", "PMC") == "")
    check("Regional Vice President at X -> L3",
          level_for(title_from_results([{"title": "Dara Vaziri - Regional Vice President at TAM "
                                                  "Residential | LinkedIn"}],
                                       "Dara Vaziri", "TAM Residential")) == "L3")
    names = campaign_names("dev")
    check("4 campaigns per env", list(names.values()) == [f"dev-referral/L{i}" for i in range(1, 5)]
          and campaign_names("prod")["L2"] == "referral/Leasing/L2")
    from .smartlead import to_smartlead_delays
    check("sequence: rewrite, then a threaded bump 4 days later (Smartlead before-delays [0, 4])",
          to_smartlead_delays([s.delay_after_days for s in sequence()]) == [0, 4]
          and sequence()[1].variants[0].subject == ""
          and sequence()[0].variants[0].body == "{{ref_body}}")
    dev_cfg = campaign_config("dev", senders=[DEV_SENDER])
    prod_cfg = campaign_config("prod", senders=["a@x.com"])
    check("dev: 24/7 GMT, plain text, no tracking, stop on reply, one sender",
          dev_cfg["schedule"]["days_of_the_week"] == list(range(7))
          and dev_cfg["settings"]["send_as_plain_text"] is True
          and dev_cfg["settings"]["stop_lead_settings"] == "REPLY_TO_AN_EMAIL"
          and dev_cfg["senders"] == [DEV_SENDER])
    check("prod: Mon-Fri 09:00-18:00 America/Detroit like the live campaigns",
          prod_cfg["schedule"]["timezone"] == "America/Detroit"
          and prod_cfg["schedule"]["days_of_the_week"] == [1, 2, 3, 4, 5]
          and prod_cfg["schedule"]["start_hour"] == "09:00")
    check("html field format: <p> per paragraph, <br> per line, escaped",
          to_field("a & b\nc\n\nBest,\nLuka", "html") == "<p>a &amp; b<br>c</p><p>Best,<br>Luka</p>")
    check("text field format: newlines kept as-is",
          to_field("a & b\nc\n\nBest,\nLuka", "text") == "a & b\nc\n\nBest,\nLuka")
    check("no opt-out line (Luka 2026-10-21): stripped from first email and bump, the rest kept",
          without_opt_out("Dana, hi.\n\nBest,\nLuka\n\n" + OPT_OUT_LINE) == "Dana, hi.\n\nBest,\nLuka"
          and without_opt_out("Hi.\n\nBest,\nLuka\n\nNot a fit? Just reply stop and I won’t email again")
          == "Hi.\n\nBest,\nLuka"
          and without_opt_out("Worth a look?\n\nBest,\nLuka") == "Worth a look?\n\nBest,\nLuka"
          and without_opt_out("") == "")
    check("the rewrite model is told not to write an opt-out line of its own",
          "Never write an opt-out or unsubscribe line" in REWRITE_INSTRUCTIONS)

    class FakeAttio:
        dry_run = False

        def __init__(self, existing=None):
            self.existing, self.created, self.requests, self.merged = existing, [], [], []
            self.writes_skipped = 0

        def resolve_by(self, obj, attribute, value):
            return self.existing

        def create(self, obj, values):
            self.created.append((obj, values))
            return {"data": {"id": {"record_id": "y-new"}}}

        def merge(self, *a, **k):
            self.merged.append(a)

        def _request(self, method, path, body=None):
            self.requests.append((method, path, body))
            return {}

    rec = {"y_email": "AlexandraH@PMCPropertyGroup.com", "y_name": "Alexandra Haughey",
           "first_name": "Alexandra", "last_name": "Haughey", "title": "Leasing Agent",
           "level": "L1", "company_id": "co-pmc", "person_id": "p-sharee",
           "x_name": "Sharee Covington", "x_email": "shareec@pmcpropertygroup.com",
           "company": "PMC Property Group Apartments", "original_left": True, "scope": "leasing items",
           "campaign_name": "referral/Leasing/L1",
           "original_campaign": "sales/Leasing/L1/Agent/11-250/intro"}

    class BankAttio:
        """Just enough Attio for resolve.Resolver + write.Writer + notes."""

        def __init__(self, people=None, enrollments=None, dry_run=False):
            self.people, self.enrollments, self.dry_run = dict(people or {}), list(enrollments or []), dry_run
            self.companies = {"co-pmc": {"id": {"record_id": "co-pmc"}, "values": {
                "name": [{"value": "PMC Property Group Apartments"}],
                "domains": [{"domain": "pmcpropertygroup.com"}]}}}
            self.created, self.merged, self.appended, self.requests = [], [], [], []
            self.writes_skipped = 0

        def resolve_by(self, obj, attribute, value):
            return self.people.get(str(value).lower()) if obj == "people" else None

        def by_ids(self, obj, ids):
            return {i: self.companies[i] for i in ids if i in self.companies}

        def query(self, obj, filter=None, limit=500):
            return []

        def create(self, obj, values):
            if self.dry_run:
                self.writes_skipped += 1
                return None
            self.created.append((obj, values))
            return {"data": {"id": {"record_id": f"{obj}-new"}, "values": {}}}

        def merge(self, obj, record_id, values):
            self.merged.append((obj, record_id, values))

        def append_multiselect(self, obj, record_id, values):
            self.appended.append((obj, record_id, values))

        def referencing(self, obj, attribute, ids, target_object="people"):
            return [e for e in self.enrollments if e["person"] in ids]

        def _request(self, method, path, body=None):
            self.requests.append((method, path, body))
            return {"data": {}}

    bank = BankAttio()
    done = bank_referral(bank, rec, campaign_id="4104577", campaign_name="referral/Leasing/L1",
                         smartlead_lead_id="4715000001", today="2026-10-08")
    people = [v for o, v in bank.created if o == "people"]
    enrol = [v for o, v in bank.created if o == "campaign_enrollments"]
    person = people[0] if people else {}
    check("bank: Y created through write.Writer: name parts, email, title, seniority, level, "
          "X's company, found_via referral",
          done["y_created"] and person.get("email_addresses") == ["alexandrah@pmcpropertygroup.com"]
          and person.get("name", [{}])[0].get("full_name") == "Alexandra Haughey"
          and person.get("job_title") == "Leasing Agent" and person.get("seniority") == "IC"
          and person.get("target_level") == "L1" and person.get("found_via") == "referral"
          and person.get("company") == [{"target_object": "companies", "target_record_id": "co-pmc"}])
    check("bank: the enrollment like dispatch: smartlead, campaign id, lead id, Active, Email",
          len(enrol) == 1 and enrol[0]["provider"] == "smartlead"
          and enrol[0]["smartlead_campaign_id"] == "4104577"
          and enrol[0]["smartlead_lead_id"] == "4715000001" and enrol[0]["outcome"] == "Active"
          and enrol[0]["channel"] == "Email" and enrol[0]["campaign_name"] == "referral/Leasing/L1"
          and enrol[0]["person"][0]["target_record_id"] == "people-new"
          and enrol[0]["company"][0]["target_record_id"] == "co-pmc")
    check("bank: a note on Y and on X: 'Referred by Sharee Covington (shareec@...), scope: leasing items'",
          [r[2]["data"]["parent_record_id"] for r in bank.requests] == ["people-new", "p-sharee"]
          and all("Referred by Sharee Covington (shareec@pmcpropertygroup.com), scope: leasing items"
                  in r[2]["data"]["content"] for r in bank.requests))
    known = BankAttio(people={"alexandrah@pmcpropertygroup.com": {
        "id": {"record_id": "y-old"}, "values": {"email_addresses": [{"email_address": "x"}]}}},
        enrollments=[{"person": "y-old", "id": {"record_id": "enr-old"},
                      "values": {"smartlead_campaign_id": [{"value": "4104577"}]}}])
    done2 = bank_referral(known, rec, campaign_id="4104577", campaign_name="referral/Leasing/L1",
                          smartlead_lead_id="1", today="2026-10-08", previous={"notes": ["y-old", "p-sharee"]})
    check("bank is idempotent: resolved by email, no second person, no second enrollment, no repeat notes",
          not done2["y_created"] and done2["y_person"] == "y-old" and done2["enrollment"] == "enr-old"
          and not [o for o, _ in known.created] and known.requests == [])
    class NameAttio(BankAttio):
        """Alexandra is banked by the finder (no email): one person by name at PMC."""

        def query(self, obj, filter=None, limit=500):
            if obj == "people":
                return [{"id": {"record_id": "y-banked"}, "values": {
                    "name": [{"full_name": "Alexandra Haughey", "first_name": "Alexandra",
                              "last_name": "Haughey"}],
                    "company": [{"target_object": "companies", "target_record_id": "co-pmc"}]}}]
            return []

        def _request(self, method, path, body=None):
            if method == "GET" and "/companies/records/co-pmc" in path:
                return {"data": self.companies["co-pmc"]}
            return super()._request(method, path, body)

    named = NameAttio()
    done3 = bank_referral(named, rec, campaign_id="4104577", campaign_name="referral/Leasing/L1",
                          smartlead_lead_id="1", today="2026-10-08")
    merged_y = [v for o, rid, v in named.merged if o == "people" and rid == "y-banked"]
    check("bank: a finder-banked same-name person at X's company (no email) is Y: email added, "
          "no second person, enrollment on that record",
          done3.get("adopted_by_name") == "y-banked" and done3["y_person"] == "y-banked"
          and not [o for o, _ in named.created if o == "people"]
          and any(v.get("email_addresses") == ["alexandrah@pmcpropertygroup.com"] for v in merged_y)
          and any(o == "campaign_enrollments" for o, _ in named.created))
    dry = BankAttio(dry_run=True)
    bank_referral(dry, rec, campaign_id="4104577", campaign_name="referral/Leasing/L1",
                  smartlead_lead_id="1", today="2026-10-08")
    check("bank dry run: nothing created, no notes", dry.created == [] and dry.requests == [])

    # DS-4/W5a (2026-10-26): to_field('html') delegates to smartlead.html_field.
    sample = "Line one.\n\nLine two & <more>."
    check("to_field('html') delegates to smartlead.html_field (byte for byte)",
          to_field(sample, "html") == html_field(sample))
    check("to_field('html') still escapes & and < and keeps paragraphs/line breaks",
          to_field(sample, "html")
          == "<p>Line one.</p><p>Line two &amp; &lt;more&gt;.</p>")
    check("to_field('text') is untouched by the delegation (still raw)",
          to_field(sample, "text") == sample)

    # F16.10 (2026-10-26): bank_referral carries X's hook_id/magnet_id/
    # config_version onto Y's freshly created enrollment when W6's call
    # site passes magnet_ref; never onto an already-existing one.
    ref_bank = BankAttio()
    ref_done = bank_referral(ref_bank, rec, campaign_id="4104577",
                             campaign_name="referral/Leasing/L1", smartlead_lead_id="9",
                             today="2026-10-26",
                             magnet_ref={"hook_id": "H1", "magnet_id": "24",
                                        "config_version": "oc-abc123def4"})
    ref_enrol = [v for o, v in ref_bank.created if o == "campaign_enrollments"][0]
    check("a fresh enrollment carries X's hook_id/magnet_id/config_version",
          (ref_enrol.get("hook_id"), ref_enrol.get("magnet_id"), ref_enrol.get("config_version"))
          == ("H1", "24", "oc-abc123def4"))
    no_ref_bank = BankAttio()
    bank_referral(no_ref_bank, rec, campaign_id="4104577", campaign_name="referral/Leasing/L1",
                  smartlead_lead_id="9", today="2026-10-26")
    no_ref_enrol = [v for o, v in no_ref_bank.created if o == "campaign_enrollments"][0]
    check("no magnet_ref: nothing extra on the enrollment, no empty keys either",
          not ({"hook_id", "magnet_id", "config_version"} & set(no_ref_enrol)))
    partial_bank = BankAttio()
    bank_referral(partial_bank, rec, campaign_id="4104577", campaign_name="referral/Leasing/L1",
                  smartlead_lead_id="9", today="2026-10-26",
                  magnet_ref={"hook_id": "H1", "magnet_id": "", "config_version": None})
    partial_enrol = [v for o, v in partial_bank.created if o == "campaign_enrollments"][0]
    check("a partial magnet_ref carries only the non-blank keys",
          {k: v for k, v in partial_enrol.items()
           if k in ("hook_id", "magnet_id", "config_version")} == {"hook_id": "H1"})
    existing_bank = BankAttio(people={"alexandrah@pmcpropertygroup.com": {
        "id": {"record_id": "y-old2"}, "values": {"email_addresses": [{"email_address": "x"}]}}},
        enrollments=[{"person": "y-old2", "id": {"record_id": "enr-old2"},
                      "values": {"smartlead_campaign_id": [{"value": "4104577"}]}}])
    existing_done = bank_referral(existing_bank, rec, campaign_id="4104577",
                                  campaign_name="referral/Leasing/L1", smartlead_lead_id="1",
                                  today="2026-10-26", previous={"notes": ["y-old2", "p-sharee"]},
                                  magnet_ref={"hook_id": "H1", "magnet_id": "24",
                                             "config_version": "oc-abc123def4"})
    check("an already-existing enrollment is never touched by magnet_ref "
          "(create-only, DS-2): no campaign_enrollments create call at all",
          existing_done["enrollment"] == "enr-old2"
          and [o for o, _ in existing_bank.created if o == "campaign_enrollments"] == [])

    print(f"\n{len(failures)} failing check(s)" if failures else "\nall referrals checks passed")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--selftest", action="store_true")
    sub = parser.add_subparsers(dest="cmd")
    c = sub.add_parser("campaigns")
    c.add_argument("--env", choices=("dev", "prod"), required=True)
    c.add_argument("--apply", action="store_true")
    f = sub.add_parser("falsify")
    f.add_argument("--campaign-id", required=True)
    f.add_argument("--to", default="lukaeric@naironapp.com")
    f.add_argument("--n", type=int, default=1)
    f.add_argument("--apply", action="store_true")
    rf = sub.add_parser("refresh-cards", help="pending cards with no title: the lookup again")
    rf.add_argument("--env", choices=("dev", "prod"), required=True)
    rf.add_argument("--apply", action="store_true")
    rc = sub.add_parser("rebuild-cards", help="old pending referral cards -> the compact layout")
    rc.add_argument("--env", choices=("dev", "prod"), required=True)
    rc.add_argument("--apply", action="store_true")
    rw = sub.add_parser("rewrite-card", help="a pending card's email again under today's rules")
    rw.add_argument("--env", choices=("dev", "prod"), required=True)
    rw.add_argument("--y", required=True, help="the referred person's email (the card's Y)")
    rw.add_argument("--title", default=None, help="a corrected title for Y (sets the level)")
    rw.add_argument("--apply", action="store_true")
    b = sub.add_parser("backfill")
    b.add_argument("--lead", action="append", default=None,
                   help="a past lead whose reply named a replacement (repeatable); "
                        "default: the sales-lane one in BACKFILL_LEADS")
    b.add_argument("--function", default="gtm-reply-agent")
    b.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if getattr(args, "cmd", None) == "backfill" and not args.lead:
        args.lead = list(BACKFILL_LEADS)
    if args.selftest:
        return 0 if not selftest() else 1
    if args.cmd == "campaigns":
        return cmd_campaigns(args)
    if args.cmd == "falsify":
        return cmd_falsify(args)
    if args.cmd == "backfill":
        return cmd_backfill(args)
    if args.cmd == "rebuild-cards":
        return cmd_rebuild_cards(args)
    if args.cmd == "refresh-cards":
        return cmd_refresh_cards(args)
    if args.cmd == "rewrite-card":
        return cmd_rewrite_card(args)
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
