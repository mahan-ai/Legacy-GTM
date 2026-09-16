# Mailboxes for Smartlead: what we need from Jay (2026-09-16)

We are moving sending from Instantly to Smartlead. Instantly-managed inboxes
cannot move, so every mailbox Jay provides must be connectable to Smartlead
ourselves. Two ways in; the first is fully automated on our side.

**Update, 2026-09-16.** Jay's platform is Inbox Insiders (inboxinsiders.io).
Its Inbox Insiders → Smartlead integration is connected and verified by
Luka: mailboxes Jay uploads to Inbox Insiders land directly in Smartlead
through that saved integration, no CSV or manual connect step needed on our
side for those. Smartlead still shows 0 email accounts as of this writing:
the integration is live, uploads have not. The CSV path below stays the
fallback for any mailbox that does not go through Inbox Insiders.

## Target

| | |
|---|---|
| Mailboxes | 150 to 220 |
| Domains | about 30, 5 to 8 mailboxes each |
| Sends per mailbox per day | 10 to 15 after warmup, 2 to 5 during warmup |
| Provider | Microsoft 365 or Google Workspace preferred; plain SMTP/IMAP accepted |
| Sender identity | first name, last name per mailbox (Luka Eric or the persona we agree) |
| DNS | SPF, DKIM, DMARC published per domain; a custom tracking domain per domain is a plus |

## Path 1: credentials CSV, connected by API in one run (preferred)

One row per mailbox, exactly these columns:

    email, first_name, last_name, smtp_host, smtp_port, smtp_user, smtp_password, imap_host, imap_port, imap_user, imap_password, daily_limit

- Microsoft 365: SMTP AUTH must be enabled for each mailbox (tenant or per
  mailbox) and the password must be an app password if MFA is on.
  Hosts: `smtp.office365.com:587`, `outlook.office365.com:993`.
- Google Workspace: 2-step verification on and an app password per mailbox,
  or "less secure app" disabled equivalents are not enough; app passwords are.
  Hosts: `smtp.gmail.com:587`, `imap.gmail.com:993`.
- Plain SMTP providers: whatever hosts they document.

Our fleet tool connects every row through Smartlead's email-accounts API,
turns warmup on, sets BCC to `crm@naironai.com` on every account, adds the
account to the shared pool every campaign uses, and writes one report line
per mailbox: connected, or failed with the vendor's message. Deliver the CSV
through a channel that is not chat, and rotate the passwords after we confirm
the connection if Jay prefers.

## Path 2: OAuth-only mailboxes (Microsoft or Google without SMTP AUTH)

Smartlead connects these one at a time through a consent screen. There is no
API for that step. We can drive the browser with Luka logged in, but it is
one consent per mailbox, so for 150 to 220 accounts Path 1 is strongly
preferred. If some mailboxes can only be OAuth, list them separately with
their login and we schedule a session.

## What we do not need

Instantly-provisioned inboxes, warmup services outside Smartlead, lead
databases, or any tooling beyond the mailboxes and their DNS.

## After connection

Warmup runs two to three weeks in Smartlead before the fleet carries full
volume. Campaigns are already prepared on our side (35, plain text, one
shared pool); leads start flowing on Luka's go.
