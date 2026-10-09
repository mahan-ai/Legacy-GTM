"""
What a lead actually wrote: their reply without quoted history, signature or
disclaimer (Luka, 2026-10-09: "dont include trimmings of their email
signature etc." / "i just want to know what text they wrote and sent").

Bill Sisson's "Please send me info on who you are?" came with a 15-line
signature and a "NOTE TO RECIPIENT" disclaimer. Jev read the whole email as
other_human 0.53 / question 0.42; the bare first line reads question 0.95.
So the same trimmed text feeds Jev, every Slack quote of their reply (the
alert parent, "*Name replied:*", the compact threads, the referral card)
and the reply sheet's "Their reply". The reply agent's model still reads the
full Smartlead thread.

Stdlib only, pure functions; `events.py` and `reply_agent.py` both import
this module (neither imports the other's helpers for it).
"""
from __future__ import annotations

import html as html_mod
import re

# ───────────────────────────────────────────── HTML / quoted history

_HTML_QUOTE_START = re.compile(
    r'(?is)<div[^>]*class="[^"]*gmail_quote|<blockquote|<div[^>]*id="divRplyFwdMsg"'
    r'|<div[^>]*id="appendonsend"|<hr[^>]*id="stopSpelling"')
_TEXT_QUOTE_START = re.compile(
    r"(?im)^[ \t]*(On\b[^\n]{0,300}(\n[^\n]{0,300})?wrote:[ \t]*$"
    r"|-{2,}[ \t]*Original Message[ \t]*-{2,}|_{10,}[ \t]*$"
    r"|From:[^\n]*\n(Sent|Date):)")
_HTML_TAG = re.compile(r"(?i)<(p|div|br|html|body|span|blockquote|table|font|b|i|a)\b[^>]*>")


def html_to_text(value: str | None, *, cut_quotes: bool = True) -> str:
    """Readable text from an email body: line breaks kept, tags and
    entities gone, quoted history cut (Gmail/Outlook markers, `On ...
    wrote:`, `>` lines). Falls back to the uncut text if cutting would
    leave nothing."""
    raw = str(value or "")
    text = raw
    if _HTML_TAG.search(raw):
        body = raw
        if cut_quotes:
            match = _HTML_QUOTE_START.search(body)
            if match and match.start() > 0:
                body = body[:match.start()]
        body = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", body)
        # `<br id="lineBreakAtBeginningOfSignature">` (Apple Mail) is a break too,
        # and a block that opens starts a new line (Bill Sisson, 2026-10-09).
        body = re.sub(r"(?i)<br\b[^>]*>", "\n", body)
        body = re.sub(r"(?i)</(p|div|li|tr|h[1-6]|blockquote)>", "\n", body)
        body = re.sub(r"(?i)<(p|div|li|tr|h[1-6])\b[^>]*>", "\n", body)
        body = re.sub(r"<[^>]+>", "", body)
        text = html_mod.unescape(body)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    if cut_quotes:
        match = _TEXT_QUOTE_START.search(text)
        if match and text[:match.start()].strip():
            text = text[:match.start()]
        lines = text.split("\n")
        for i, line in enumerate(lines):
            if line.lstrip().startswith(">") and "\n".join(lines[:i]).strip():
                text = "\n".join(lines[:i])
                break
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text and cut_quotes:
        return html_to_text(value, cut_quotes=False)
    return text


# ───────────────────────────────────────────── signature trimming

# Where the reply ends: the first line that is one of these.
_QUOTE_LINE = re.compile(r"(?i)^(>|on\b.{0,300}\bwrote:?\s*$|from:\s|-{2,}\s*original|_{5,}\s*$)")
_SENT_FROM = re.compile(r"(?i)^(sent from my\b|sent from (outlook|mail|yahoo)\b|get outlook for\b)")
_SEPARATOR = re.compile(r"^(--|__+|-{3,}|—)\s*$")
_DISCLAIMER = re.compile(
    r"^\W*(NOTE TO RECIPIENT|CONFIDENTIAL|Confidentiality (Notice|Note|Statement|Disclaimer)"
    r"|Confidential:|DISCLAIMER\b|Disclaimer:"
    r"|this e-?mail and any (files|attachments)|this (e-?mail|message) (and any attachments )?"
    r"(is|may (be|contain)) (intended|confidential|privileged))", re.IGNORECASE)
_DISCLAIMER_UPPER = re.compile(r"^\W*(NOTE TO RECIPIENT|CONFIDENTIAL)")  # case matters for these two
_PHONE_LABEL = re.compile(
    r"(?i)^\W*(ph|phone|tel|telephone|fax|cell|cellphone|mobile|mob|direct|office|main|"
    r"[mopctf])\b\.?\s*[:.#]?\s*[+(]?\d")
_PHONE_ONLY = re.compile(r"^\W*\+?\(?\d[\d\s().\-/]{6,}\d\W*$")
_EMAIL_LINE = re.compile(r"(?i)^\W*(mailto:)?[\w.+'-]+@[\w-]+(\.[\w-]+)+\W*$")
_URL_LINE = re.compile(r"(?i)^\W*((https?://|www\.)\S+|\[link\])\W*$")
_SIGN_OFF = re.compile(
    r"(?i)^(thanks|thank you|thanks so much|many thanks|thanks again|best|all the best|best regards"
    r"|regards|kind regards|warm regards|warmly|cheers|sincerely|respectfully|thx|ty)"
    r"(\s+[A-Za-z.'\-]+){0,2}\s*[,.!]*\s*$")
_GREETING = re.compile(r"(?i)^(hi|hello|hey|dear|good (morning|afternoon|evening)|luka)\b[^.?!]{0,30}[,:!.]?\s*$")
_NAME_PARTICLES = frozenset({"de", "da", "del", "der", "di", "du", "la", "le", "van", "von", "st"})
NAME_LINE_MAX_WORDS = 5


def _name_tokens(*names: str | None) -> set[str]:
    """Lower-cased name words of 2+ letters ("W.L." gives nothing)."""
    out = set()
    for name in names:
        for token in re.findall(r"[A-Za-z][A-Za-z'\-]+", str(name or "")):
            if len(token) >= 2:
                out.add(token.lower())
    return out


def _is_name_line(line: str, names: set[str]) -> bool:
    """A short signature line with their name in it ("W.L. Sisson <><",
    "John Smith | CEO"): at most 5 words, one of them their first or last
    name, and no lower-case word ("Yes, Bill would love to" is a sentence)."""
    if not names:
        return False
    words = line.split()
    if not words or len(words) > NAME_LINE_MAX_WORDS:
        return False
    letters = [re.sub(r"[^A-Za-z'\-]", "", w) for w in words]
    if not any(w.lower() in names for w in letters if w):
        return False
    return not any(w and w.islower() and w.lower() not in _NAME_PARTICLES for w in letters)


def _is_disclaimer(line: str) -> bool:
    match = _DISCLAIMER.match(line)
    if not match:
        return False
    head = match.group(1)
    if head.upper() in ("NOTE TO RECIPIENT", "CONFIDENTIAL"):
        # "Confidentially, ..." or "Note to recipient" in a sentence is not one.
        return bool(_DISCLAIMER_UPPER.match(line))
    return True


def _cut_at(line: str) -> bool:
    """A line where their own words have ended (the line itself goes too)."""
    return bool(_QUOTE_LINE.match(line) or _SENT_FROM.match(line) or _SEPARATOR.match(line)
                or _is_disclaimer(line) or _PHONE_LABEL.match(line) or _PHONE_ONLY.match(line)
                or _EMAIL_LINE.match(line) or _URL_LINE.match(line))


def reply_body(text: str | None, lead_first: str | None = None, lead_last: str | None = None) -> str:
    """Their reply up to where their own words end. Cuts at the first line
    that is quoted history ("On ... wrote:", "From:", "-----Original", a
    ">" line), "Sent from my ...", a "--" / "__" separator, a disclaimer
    ("NOTE TO RECIPIENT", "CONFIDENTIAL", "This email and any
    attachments"), a phone / Ph: / Tel / Fax / Cell line, a bare email
    address or URL line, or a short line with their first or last name
    ("W.L. Sisson <><"). A sign-off line (Thanks, Best, Regards, Cheers,
    Sincerely, Thank you) is kept and everything after it goes. A name or
    sign-off line only counts once they have written something above it
    (a greeting does not count), and a sign-off followed by a question is
    not one. Never empty: when the cut would leave nothing, the original
    text comes back."""
    original = str(text or "")
    lines = original.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    names = _name_tokens(lead_first, lead_last)
    kept: list[str] = []
    content = False   # a non-greeting line of theirs above this one
    for i, raw in enumerate(lines):
        line = raw.strip().strip("﻿​")
        if not line:
            kept.append("")
            continue
        if _cut_at(line):
            break
        if content and _is_name_line(line, names):
            break
        if content and _SIGN_OFF.match(line):
            following = next((x.strip() for x in lines[i + 1:] if x.strip()), "")
            if not following.endswith("?"):
                kept.append(raw.rstrip())
                break
        kept.append(raw.rstrip())
        if not _GREETING.match(line):
            content = True
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
    return body if body else original.strip()


def split_name(name: str | None) -> tuple[str, str]:
    """('Bill', 'Sisson') from 'Bill Sisson'; ('', '') from nothing. An
    email address is no name."""
    value = str(name or "").strip()
    if not value or "@" in value:
        return "", ""
    parts = value.split()
    return parts[0], (parts[-1] if len(parts) > 1 else "")
