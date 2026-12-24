# guardrails

Checks what goes to a provider and what comes back. So far: personal data.

```
"call 98765 43210"  ->  "call [PHONE_1]"  ->  provider  ->  "I will call [PHONE_1]"  ->  "I will call 98765 43210"
```

| File, in reading order | Job |
|---|---|
| `find.go` | Finds the personal data of a text. **Start here** |
| `plain.go` | Brings digits, dashes and spaces of any alphabet to their usual form first |
| `phone.go`, `aadhaar.go`, `email_and_pan.go` | The rules for each kind, with an example beside each |
| `search.go` | Runs these rules only where a text has long rows of digits, because they are slow |
| `placeholders.go` | Which placeholder stands for which value, and the way back |
| `request.go` | Goes through all texts of a request |
| `restored_stream.go` | Puts the values back into an answer while it arrives |

## Worth knowing

- **All of it takes values and returns values.** It asks nobody and stores nothing.
- **A false alarm is cheap, a miss is not.** The caller gets the hidden value back and does not notice. So in doubt we hide.
- **A placeholder can be cut in two by a stream.** The end of a piece waits if it could be the beginning of one of our placeholders, and only then.
- **`Hidden` must never be logged.** Its `Counts` may.

Why rules and not a model: [ADR 0036](../../../docs/decisions/0036-how-personal-data-is-found-v1.md).
