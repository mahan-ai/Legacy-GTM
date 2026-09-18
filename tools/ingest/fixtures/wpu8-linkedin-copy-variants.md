# LinkedIn sequences — fixture (WPU8 U1, good doc)

Intro paragraph, discarded by the parser (no `li/` prefix, and no
`## ` heading in the first place).

## li/podcast/L4/Owner/no-note

**Approve:** yes

The backward-compatibility section: zero `**Variant N**` labels anywhere.
Every `bodies` tuple here must come back length 1.

**Request**
```
(blank — no note, plain connection request)
```

**Message 1**
```
{{first_name}}, {{outreach_hook}} would love to trade notes on the show.

- {{sender_first_name}}
```

**Message 2**
```
Circling back on that — still worth a quick chat?

- {{sender_first_name}}
```

**Message 3**
```
Last note from me on this one.

- {{sender_first_name}}
```

---

## li/sales/L3/Ops/note

**Approve:** yes

A real note request, one message with a variant, one message with two
variants, one message with none — the mixed shape the parser has to
handle in a single slot without cross-contaminating the next one.

**Request**
```
{{first_name}}, noticed how you run ops at {{company_name}} and wanted to connect directly.
```
**Variant 2**
```
{{first_name}}, saw the work your team does at {{company_name}} and wanted to connect.
```

**Message 1**
```
{{first_name}}, following up about {{company_name}}.

- {{sender_first_name}}
```
**Variant 2**
```
{{first_name}}, circling back on {{company_name}}.

- {{sender_first_name}}
```

**Message 2**
```
{{personalization}} — following up on {{company_name}}.

- {{sender_first_name}}
```
**Variant 2**
```
{{personalization}} — a quick follow-up regarding {{company_name}}.

- {{sender_first_name}}
```
**Variant 3**
```
{{personalization}} — checking back in about {{company_name}}.

- {{sender_first_name}}
```

**Message 3**
```
Last note, point me to the right person at {{company_name}}.

- {{sender_first_name}}
```

---

## li/content/L2/Manager/no-note

**Variant:** L2 Manager, content, no-note

The descriptor line above is a per-campaign label, not a `**Variant N**`
block — it has a colon, no digit, and must never be read as one. This
section's blank request stays a single body; only message 1 carries a
real variant.

**Request**
```
(blank — no note, plain connection request)
```

**Message 1**
```
{{first_name}}, {{outreach_hook}} thought this might be useful for your team.

- {{sender_first_name}}
```
**Variant 2**
```
{{first_name}}, quick share — {{outreach_hook}} thought your team might find this useful.

- {{sender_first_name}}
```

**Message 2**
```
Following up in case it got buried.

- {{sender_first_name}}
```

**Message 3**
```
Last one from me on this.

- {{sender_first_name}}
```
