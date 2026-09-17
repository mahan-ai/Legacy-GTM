# LinkedIn sequences — fixture (WPL3 Unit 1, bad doc)

Intro paragraph, discarded (no `li/` prefix).

## li/podcast/L4/Owner/no-note

Approve: yes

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

## li/bad/L4/Owner/no-request

**Message 1**
```
Body without a request block at all.

- {{sender_first_name}}
```

---

## li/bad/L4/Owner/no-messages

**Request**
```
(blank — no note, plain connection request)
```

---

## li/bad/L4/Owner/gap

**Request**
```
(blank — no note, plain connection request)
```

**Message 1**
```
First body.

- {{sender_first_name}}
```

**Message 3**
```
Third body; message 2 is missing.

- {{sender_first_name}}
```

---

## li/bad/L4/Owner/blank-message

**Request**
```
(blank — no note, plain connection request)
```

**Message 1**
```
(blank — no note, plain connection request)
```

**Message 2**
```
Second body.

- {{sender_first_name}}
```

---

## li/bad/L4/Owner/no-fence

**Request**
```
(blank — no note, plain connection request)
```

**Message 1**
No fenced body follows this label at all.

