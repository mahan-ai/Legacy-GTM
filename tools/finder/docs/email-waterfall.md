# tools/finder — email waterfall: the free checks

Covers: the three near-free checks run before a paid email finder
(team-page emails, the catch-all MX control, the every-pattern test) and
their measured hit rates. Cross-link:
`context/research/reports/Pay per find email finders.md`.
Moved verbatim from tools/finder/CLAUDE.md on 2026-10-10; the rules an
agent needs every turn stay in that file.

---

## Email waterfall: the free checks (2026-10-08)

**Why.** The pay-per-find report (`context/research/reports/Pay per find
email finders.md`, "Three free checks") asked for three near-free checks
before buying another finder. Evidence for all three:
`runs/2026-10-08-email-free-checks.json`.

**1. Team-page emails (built).** `teampage.site_email` keeps a person's
own address when the page prints it: copied from the page text (mailto
links and Cloudflare-obfuscated spans are written into the text by
`html_to_text`), at the account's domain or its redirect host, never a
shared inbox (`ROLE_LOCALS` / `ROLE_PREFIXES`: info@, leasing@, office@...),
within 150 characters of the name with no other extracted name between,
reading as the person's (`fits_name`: firstlast, flast, firstl, lastfirst,
lastf with any separators, or starts/ends with the first name; the bare
last name never counts), and only when exactly one address qualifies.
Deterministic, no model, no spend; the find path still imports no email
station. `merge` carries it onto `FoundPerson.email`, `find` writes the
facts file above, ingest banks it `Unknown`, and `contact` checks it first
(below). Measured on 30 already-searched accounts (free re-read, no Apify,
no model): **9 of 96** website-found target-role people (9.4%) had their
own address printed, on 3 of 30 accounts (3 C-suite, 1 head of leasing, 1
head of operations, 4 leasing agents); 14 of 30 accounts print some
own-domain address, mostly `info@`.

**`contact`: an unverified address on file goes first.** A pick whose
record holds an address at the account's domain with no grade or
`Unknown` (`contact.PENDING_GRADES`, flag `contact:pending_on_file`) is
verified on the `recheck` stage (vulnv, $0.002) before any paid rung:
valid is used (writes only the grade and `contact_checked_at`, and the
pattern teaches its colleagues in the same run); invalid falls through and
the dead address is dropped (Invalid written if nothing else is found);
unconfirmed falls through and is never graded Invalid. Report block
`pending_on_file` (`picks`, `used`, `fell_through`).

**2. The catch-all control could never say yes (fixed).** Asked the
domains' own MX at RCPT about one random garbage address (free SMTP probe
from the operator machine, no DATA): of 125 account domains of failed
lookups, **28 accept any address (22%; 28 of 101 with a definite answer,
28%)**, 73 reject, 23 unknown, 1 blocked. On those 28 garbage addresses
vulnv said `invalid` 28/28, Icypeas not found 28/28, Enrow invalid 27/28.
Why: vulnv's README lists only `valid` / `invalid` / `invalid_format` /
`error`; it resolves accept-all servers itself, so a garbage control run
through it can never come back all-valid. Its `valid` on real people at
those domains held up: on 25 vulnv-Verified addresses there, Enrow agreed
24/25 and Icypeas 21/25 (6 "probable"); on 10 vulnv-Invalid ones the
vendors called 4-5 valid (vulnv is conservative). The fix:
`probe_catch_all(..., mx_probe=)` asks the domain's own MX
(`mxprobe.probe`) about the SAME three garbage addresses; all three
accepted is `'Yes'` whatever vulnv says, so verify grades a valid address
there `Catch-all` (sendable, one per account per cycle, the 2026-09-14
rule). `contact` passes it on a real run only when `catch_all_mx_probe`
is true in config (**default off, pending Luka**: on, it caps ~22% of new domains at one send per cycle, and it probes prospects' MX from our IP; never with fixtures or an injected verifier). Port 25
closed (AWS Lambda, many networks), no MX, greylisting or a policy block:
every answer `unknown` and vulnv alone decides, as before. **Not
backfilled:** the 157 domains Attio already holds as `catch_all = No` are
never re-probed (`contact` probes only blank / Unknown), so today's
Verified people stay Verified; re-probing them is Luka's call.

**3. Every-pattern test (not built).** 50 people whose lookup failed
(`convention:no_pattern` / `finder:not_found`, contact runs 10-05..08,
still no sendable email in Attio; at most 2 per domain, domains whose own
MX rejects garbage): the 6 common patterns, 300 addresses, **0 valid**
($0.49 of vulnv), and the MXs themselves rejected all 300 at RCPT as
"no such user". Bar: 8% at under $0.03 a find. These misses have no
name-pattern mailbox at that domain; only stored databases, the firm's
own pages or a role-inbox decision can reach them.

