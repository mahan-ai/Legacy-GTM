# LinkedIn sequences — fixture (WPU8 U1, bad doc)

Intro paragraph, discarded (no `li/` prefix). One malformed `li/` section
per fault, named for the fault, plus one well-formed section
(`li/good/keeper`) so the lenient test can prove it survives while the
other seven fail in isolation.

## li/bad/noncontiguous

**Request**
```
(blank — no note, plain connection request)
```

**Message 1**
```
Primary body for the noncontiguous-variant test.

- {{sender_first_name}}
```
**Variant 3**
```
A third variant with no second variant ever labelled before it.

- {{sender_first_name}}
```

---

## li/bad/too-many

**Request**
```
(blank — no note, plain connection request)
```

**Message 1**
```
Primary body for the too-many-variants test.

- {{sender_first_name}}
```
**Variant 2**
```
Second variant, phrased differently from the primary.

- {{sender_first_name}}
```
**Variant 3**
```
Third variant, phrased differently again.

- {{sender_first_name}}
```
**Variant 4**
```
Fourth variant — one more than LINKEDIN_MAX_VARIANTS allows.

- {{sender_first_name}}
```

---

## li/bad/duplicate-number

**Request**
```
(blank — no note, plain connection request)
```

**Message 1**
```
Primary body for the duplicate-variant-number test.

- {{sender_first_name}}
```
**Variant 2**
```
First attempt at a second body.

- {{sender_first_name}}
```
**Variant 2**
```
A second, conflicting attempt at the same variant number.

- {{sender_first_name}}
```

---

## li/bad/no-fence

**Request**
```
(blank — no note, plain connection request)
```

**Message 1**
```
Primary body for the no-fence test.

- {{sender_first_name}}
```
**Variant 2**
No fenced body follows this label at all.

---

## li/bad/variant-on-blank

**Request**
```
(blank — no note, plain connection request)
```
**Variant 2**
```
A request can never carry a variant when the request itself is blank.
```

**Message 1**
```
Primary body for the variant-on-blank-request test.

- {{sender_first_name}}
```

---

## li/bad/token-drift

**Request**
```
(blank — no note, plain connection request)
```

**Message 1**
```
{{first_name}}, worth a look at {{company_name}}?

- {{sender_first_name}}
```
**Variant 2**
```
{{first_name}}, thought this was worth a look for your team.

- {{sender_first_name}}
```

---

## li/bad/identical

**Request**
```
(blank — no note, plain connection request)
```

**Message 1**
```
{{first_name}}, worth a look at {{company_name}}?

- {{sender_first_name}}
```
**Variant 2**
```
{{first_name}}, worth a look at {{company_name}}?

- {{sender_first_name}}
```

---

## li/good/keeper

**Approve:** yes

**Request**
```
(blank — no note, plain connection request)
```

**Message 1**
```
{{first_name}}, {{outreach_hook}} thought you would like this.

- {{sender_first_name}}
```
**Variant 2**
```
{{first_name}}, sharing this since {{outreach_hook}} stood out.

- {{sender_first_name}}
```

**Message 2**
```
Following up in case it got buried.

- {{sender_first_name}}
```
