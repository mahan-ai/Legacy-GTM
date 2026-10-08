"""
The catch-all control's independent signal: ask the domain's own mail
server (2026-10-08).

Why. `convention.probe_catch_all` used to ask only vulnv about three
garbage addresses, and on 157 of 157 recent domains it said "not
catch-all". Measured 2026-10-08 on 125 of our account domains: the domain's
own MX accepted a random garbage address at RCPT on 28 of them (Google
Workspace catch-all routing, Barracuda / Proofpoint / arsmtp gateways,
Microsoft tenants with directory-based edge blocking off), yet vulnv called
all 28 garbage addresses `invalid`, and so did Icypeas (28 of 28) and Enrow
(27 of 28). vulnv's README lists only `valid` / `invalid` / `invalid_format`
/ `error`: it is a binary validator that resolves accept-all servers
itself, so a garbage control run through it can never come back all-valid.
It can never say yes. The server's own RCPT answer can.

How. One SMTP session per domain to its first MX (DNS over HTTPS, then the
next MX on a connection failure): EHLO, `MAIL FROM:<>`, one `RCPT TO` per
garbage address, `QUIT`. No DATA, so nothing is ever sent. Free. Each
address reads `accept` (2xx), `reject` (5xx that says the mailbox does not
exist), or `unknown` (a policy block, greylisting, a timeout, port 25
closed, no MX). Never raises.

Port 25 is open from the operator's machine (measured 2026-10-08); it is
closed on AWS Lambda and many cloud hosts, where every answer is `unknown`
and the control falls back to vulnv alone.
"""
from __future__ import annotations

import json
import smtplib
import socket
import urllib.request

DOH = 'https://dns.google/resolve?name={domain}&type=MX'
HELO = 'verify.naironai.com'
TIMEOUT_S = 20

_POLICY_WORDS = ('5.7.', 'block', 'spam', 'policy', 'blacklist', 'reputation', 'not permitted',
                 'relay', 'denied')
_NO_MAILBOX_WORDS = ('not exist', 'unknown', 'no such', 'invalid', 'not found', 'unavailable',
                     'rejected', 'disabled', 'no mailbox', 'undeliverable')


def mx_hosts(domain: str, *, opener=urllib.request.urlopen) -> list[str]:
    """The domain's MX hosts, lowest preference first; [] on any failure."""
    try:
        with opener(DOH.format(domain=domain), timeout=15) as response:
            answers = json.loads(response.read().decode()).get('Answer') or []
    except Exception:  # noqa: BLE001 - no MX is an answer of its own: unknown
        return []
    hosts = []
    for answer in answers:
        if answer.get('type') != 15:
            continue
        try:
            preference, host = str(answer.get('data') or '').split()
            hosts.append((int(preference), host.rstrip('.')))
        except ValueError:
            continue
    return [host for _, host in sorted(hosts)]


def classify(code: int, message: str) -> str:
    """One RCPT reply -> 'accept' | 'reject' | 'unknown'. Pure."""
    text = (message or '').lower()
    if 200 <= code < 300:
        return 'accept'
    if code >= 500 and not any(w in text for w in _POLICY_WORDS) and (
            '5.1.' in text or any(w in text for w in _NO_MAILBOX_WORDS)):
        return 'reject'
    return 'unknown'


def probe(domain: str, addresses: list[str], *, hosts=None, smtp_factory=smtplib.SMTP) -> list[str]:
    """Each address's verdict from the domain's own MX, in input order."""
    verdicts = ['unknown'] * len(addresses)
    for host in (hosts if hosts is not None else mx_hosts(domain))[:2]:
        try:
            session = smtp_factory(host, 25, timeout=TIMEOUT_S, local_hostname=HELO)
            try:
                session.ehlo_or_helo_if_needed()
                code, _ = session.docmd('MAIL FROM:<>')
                if code >= 400:
                    return verdicts
                for i, address in enumerate(addresses):
                    code, message = session.docmd(f'RCPT TO:<{address}>')
                    verdicts[i] = classify(code, message.decode(errors='replace')
                                           if isinstance(message, bytes) else str(message))
            finally:
                try:
                    session.quit()
                except Exception:  # noqa: BLE001
                    pass
            return verdicts
        except (OSError, smtplib.SMTPException, socket.timeout):
            continue
    return verdicts
