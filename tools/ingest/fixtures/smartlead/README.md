# fixtures/smartlead/ — recorded payloads for every endpoint, event and the HMAC triple

Built from Smartlead's documented example payloads
(`context/process/10-smartlead-migration.md` §1.1, §1.4, §1.5, §2.5, §7).
Data only — no code, no network. Consumed by the sibling `smartlead.py`
(`assemble_campaign` / `to_account`) and `test_smartlead.py`.

Provenance rule: any shape the public docs do not actually publish is a best
guess. An object-rooted file says so with a top-level `"_comment"` key. A
list-rooted file can't carry that key (it isn't an object), so its
provenance lives here instead — see `leads_by_email.json` below, which is
the one list-shaped exception (its `_comment` sits on the wrapping object,
not the `data` list itself).

## Endpoint fixtures

| File | Endpoint / body | Status |
|---|---|---|
| `campaign.json` | `GET /campaigns/{id}` | VERIFIED (documented sample) |
| `campaign_sequences.json` | `GET /campaigns/{id}/sequences` — 3 steps, deliberately out of order (seq_number 2, 1, 3), before-semantics delays `[0, 3, 5]` that must read back as our after-semantics `[3, 5, 0]` | VERIFIED (documented sample); delay-inversion arithmetic is ours, checked by the sibling round-trip test |
| `campaign_sequences_one_step.json` | same endpoint, 1-step sales campaign, delay `[0]` reads back as `[0]` | VERIFIED (documented sample) |
| `campaign_email_accounts.json` | `GET /campaigns/{id}/email-accounts` — accounts 11+12, both `bcc: luka+crm@riverwelldata.com` — the BCC-check PASS case | VERIFIED (documented sample) |
| `campaign_email_accounts_mixed_bcc.json` | same endpoint — accounts 11+13, 13 has `bcc: ""` — the BCC-check FAIL case (invariant is the intersection across assigned accounts, not the union) | VERIFIED (documented sample) |
| `campaigns_list.json` | `GET /campaigns` — 3 campaigns, ids 4001/4002/4003, real tab-convention names, statuses DRAFTED/ACTIVE/PAUSED | VERIFIED (documented sample) |
| `email_accounts.json` | `GET /email-accounts/` — the 4 fixed accounts (11 full name, 12 bare first name only, 13 blank name + blank bcc, 14 suspended + list-shaped bcc) the sibling tests assert on by id | VERIFIED (documented sample) |
| `warmup_stats.json` | `GET /email-accounts/{id}/warmup-stats` | VERIFIED (documented sample) |
| `leads_by_email.json` | `GET /leads/?email=` | **UNVERIFIED** — §7 Q2: whether this response lists every campaign membership or only one is unresolved until `--smoke` runs. Shaped as a list deliberately, so the parser is never written assuming a single membership. (List-rooted; provenance recorded here, `_comment` also carried on the wrapping object since the body is an object with a `data` list, not a bare list) |
| `add_lead_response.json` | `POST /campaigns/{id}/leads` | VERIFIED (documented sample) |
| `campaign_analytics.json` | per-campaign analytics body | **UNVERIFIED** — §7 Q12: the exact analytics path and response shape are unresolved until `--smoke` runs |
| `save_oauth_response.json` | `POST /email-accounts/save-oauth` — id 15, `type: OUTLOOK` | VERIFIED (documented sample); token fields are the literal string `"REDACTED"`, never a real-looking value |
| `save_smtp_response.json` | `POST /email-accounts/save` — id 16, SMTP/IMAP fields | VERIFIED (documented sample); `smtp_password` is the literal string `"REDACTED"` |
| `warmup_response.json` | `POST /email-accounts/{id}/warmup` | VERIFIED (documented sample) |

## Event fixtures — one per event name and per alias (design §2.5)

| File | `event_type` | Status |
|---|---|---|
| `event_email_sent.json` | `EMAIL_SENT` | VERIFIED (documented sample) |
| `event_first_email_sent.json` | `FIRST_EMAIL_SENT` | VERIFIED (documented sample) — must normalise to `None` and never fire an event (would double-count `emails_sent` alongside `EMAIL_SENT`) |
| `event_email_open.json` | `EMAIL_OPEN` | VERIFIED (documented sample) — ignored (tracking off by policy) |
| `event_email_link_click.json` | `EMAIL_LINK_CLICK` | VERIFIED (documented sample) — ignored |
| `event_email_reply.json` | `EMAIL_REPLY`, carries `reply_body` | VERIFIED (documented sample) |
| `event_email_replied.json` | `EMAIL_REPLIED` (alias of `EMAIL_REPLY`) | VERIFIED (documented sample) |
| `event_lead_replied.json` | `LEAD_REPLIED` (alias of `EMAIL_REPLY`) | VERIFIED (documented sample) |
| `event_email_bounce.json` | `EMAIL_BOUNCE` | **UNVERIFIED — no published sample, confirm against a live bounce before trusting this shape** (§7 Q11). `bounce_type`/`bounce_reason` are plausible-shaped guesses; no `email_verification` field is invented |
| `event_email_bounced.json` | `EMAIL_BOUNCED` (alias) | **UNVERIFIED**, same note as above |
| `event_lead_bounced.json` | `LEAD_BOUNCED` (alias) | **UNVERIFIED**, same note as above |
| `event_lead_unsubscribed.json` | `LEAD_UNSUBSCRIBED` | VERIFIED (documented sample); `lead_email` (dana@examplepm.com) deliberately differs from `to_email` (noreply@smartlead.ai) so a test that identity comes from `lead_email` and NOT `to_email` (design §2.5) actually fails if the module reads the wrong field |
| `event_lead_category_updated.json` | `LEAD_CATEGORY_UPDATED`, `lead_category: "Interested"` | VERIFIED (documented sample); one of the three stub mappings in `smartlead_categories.json` |
| `event_lead_category_unmapped.json` | `LEAD_CATEGORY_UPDATED`, `lead_category: "Wrong Person"` | VERIFIED shape, deliberately unmapped category — must normalise to `None` |
| `event_campaign_status_changed.json` | `CAMPAIGN_STATUS_CHANGED` | VERIFIED (documented sample) — ignored as a lead event; only ever refreshes a cached campaign status |
| `event_untracked_replies.json` | `UNTRACKED_REPLIES` | VERIFIED (documented sample) — ignored |
| `event_manual_step_reached.json` | `MANUAL_STEP_REACHED` | VERIFIED (documented sample) — ignored |
| `event_email_reply_live_enrolled.json` | `EMAIL_REPLY`, live shape, reply from the enrolled address | Key set VERIFIED: the exact keys of the real deliveries `gtm-ingest` logged 2026-10-06..08 (it logs key names only), matching Smartlead's "Threaded Replies" help page. Values invented, `secret_key` is `"REDACTED"`. No `lead_email` key, exactly like the live payload |
| `event_email_reply_other_address.json` | `EMAIL_REPLY`, live shape, `sl_lead_email` ≠ `to_email` | Same key set. The Kathleen Tandy case (audit 2026-10-08, finding #5): identity must come from `sl_lead_email`. `leadCorrespondence.repliedCompanyDomain: "DifferentCompany"` is a guess (only `"SameCompany"` is in a published sample); no code reads it |
| `event_email_reply_unmatched.json` | `EMAIL_REPLY`, live shape, neither address held in Attio | Same key set. Must alert (`events:unmatched_reply`), never a quiet ok |

## HMAC fixtures

| File | Contents | Status |
|---|---|---|
| `webhook_hmac.json` | `secret`, `body` (a short single-line JSON string), `signature` = `sha256=<hex>` where hex is the real `hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()` | Arithmetically VERIFIED — computed with a throwaway `python3 -c` one-liner, not invented. Re-derive with `python3 -c "import hmac,hashlib; print(hmac.new(b'zz-smoke-webhook-secret', b'<body>', hashlib.sha256).hexdigest())"` to check |
| `webhook_hmac_bad.json` | same `secret` and `body`, `signature` with one hex character of the good digest flipped — still valid hex, still the right length, just not the real digest | Arithmetically VERIFIED as a non-match |

**Do not reformat `body` in either HMAC fixture.** It must stay the exact
byte sequence the signature was computed over. Running it through
`json.dumps(json.loads(body))` re-serialises it — different key order or
spacing changes the bytes — and the signature check fails. That is the
precise bug this repo's Lambda must avoid on a real webhook: verify the raw
bytes before any `json.loads`, never re-serialise and re-check.
