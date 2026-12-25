# guardrails

Checks what goes to a provider and what comes back.

## Personal data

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
| `call.go` | The same for a call of a web service: says what is in it, and hides it for the trace |
| `restored_stream.go`, `restored_answer.go` | Puts the values back into an answer, while it arrives or when it is whole |

## Checks of policies

| File, in reading order | Job |
|---|---|
| `check.go` | One check: what it finds, and what stands in its place. **Start here** |
| `shapes.go` | How keys, attempts to change the instructions, database commands and program code look |
| `watched_text.go` | At which places of a request and an answer the checks look |
| `trial.go` | The same checks on texts from old traces |
| `held_stream.go` | Holds the end of a streamed text back until somebody can decide about it |

## Topics and formats

| File | Job |
|---|---|
| `topics.go` | Does a user bring up a topic that the team has blocked? |
| `related_words.go` | "Election" belongs to politics: lists for 13 common topics |
| `format.go` | Does an answer follow the JSON schema that the caller sent? |
| `work_limit.go`, `pattern_limit.go` | How much work and memory a schema may cost |

## Worth knowing

- **All of it takes values and returns values.** It asks nobody and stores nothing.
- **A false alarm is cheap, a miss is not.** The caller gets the hidden value back and does not notice. So in doubt we hide.
- **A schema comes from outside.** It may not open files or addresses, and its size, patterns, levels and steps are limited. Before that, 8 KB of schema could take 280 MB.
- **A placeholder can be cut in two by a stream.** The end of a piece waits if it could be the beginning of one of our placeholders, and only then.
- **A streamed answer is checked sentence by sentence**, so nothing leaves before it was checked ([ADR 0050](../../../docs/decisions/0050-guardrail-groups-and-policies-v1.md)).
- **`Hidden` must never be logged.** Its `Counts` may.

Why rules and not a model: [ADR 0036](../../../docs/decisions/0036-how-personal-data-is-found-v1.md). Why words first: [ADR 0037](../../../docs/decisions/0037-how-blocked-topics-are-found-v1.md). Why lists of related words and no model: [ADR 0040](../../../docs/decisions/0040-related-words-for-common-topics-v1.md).
