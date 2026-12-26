# pipeline

Takes a request through its steps. This is where all other parts meet.

```
inspect  ->  choose the models  ->  policies  ->  reserve the money  ->  look into the cache  ->  ask the models  ->  check and restore  ->  the answer leaves  ->  settle
topic,       routing                question      limits, journal        cache                  see below            schema, repair,                               limits, journal
personal data                                                                                 policies, personal data

ask the models:  for each, in order:  may it be asked?  ->  ask it  ->  learn from the result
                                      no: the next one      failed: again, the next one, or give up
```

| File, in reading order | Job |
|---|---|
| `pipeline.go` | `Ask`: the steps above. **Start here** |
| `inspect.go` | What must not leave: blocked topics, and personal data |
| `policies.go` | Runs the checks of the policies on question, answer and tools ([decision](../../../docs/decisions/0050-guardrail-groups-and-policies-v1.md)) |
| `outside_checks.go` | The checks that a moderation model or a web service does ([decision](../../../docs/decisions/0051-checks-that-ask-somebody-v1.md)) |
| `choose.go` | What the name in a request means, and which models follow from it |
| `rules.go` | What a route says about one of its models: settings, headers, tries ([decision](../../../docs/decisions/0046-rules-of-routes-v1.md)) |
| `explain.go` | Says which models a request would go to and why, without asking one ([decision](../../../docs/decisions/0048-explain-v1.md)) |
| `conversations.go` | A conversation stays with the model that answered it |
| `task.go` | The same for what is not a chat: which models can do it, and asking one of them |
| `service.go` | The same for a call of a web service ([decision](../../../docs/decisions/0049-web-services-v1.md)) |
| `tool.go` | The same for a call of a tool ([decision](../../../docs/decisions/0053-tool-servers-v1.md)) |
| `approvals.go` | A call of a tool that needs a person ([decision](../../../docs/decisions/0056-approval-of-calls-v1.md)) |
| `levels.go` | What a sensitive tool said only goes to models that may read it ([decision](../../../docs/decisions/0058-the-level-stays-with-the-conversation-v1.md)) |
| `cached.go` | Looks into the [cache](../cache/README.md) before a model is asked, and says which answers may be kept ([decision](../../../docs/decisions/0064-a-judge-for-the-cache-v1.md)) |
| `estimate.go` | How long question and answer will probably be |
| `permit.go` | May this model be asked now? Tells the breaker how it ended |
| `broken_models.go` | Tells the other gateways about a broken model, and listens to them |
| `watched_stream.go` | A streamed answer that reports its own end |
| `bill.go` | Reserves what a request will probably cost, and settles what it did cost |
| `meter.go` | Counts what one call to a provider uses, also when the provider does not say |
| `repair.go` | Holds an answer against the caller's JSON schema, and asks once more if it is wrong |
| `replayed_stream.go` | Sends a whole answer as a stream |
| `shadow.go` | Sends a copy of a live request to one more model, to compare it ([decision](../../../docs/decisions/0069-shadows-and-shares-v1.md)) |
| `trace.go` | Describes afterwards what happened to a request |
| `transcript.go` | The beginning of question and answer, for the trace |
| `chaos.go` | The header with which tests let a provider fail |
| `problems.go`, `refusals.go` | What a caller is told when no other model could help, or when a limit is reached |

## Worth knowing

- **An attempt ends when the answer ends**, not when it begins. A provider that breaks off in the middle has failed.
- **A break in the middle can be hidden from a caller who wants the whole answer**, because that caller has seen nothing yet. A streamed answer cannot be repaired: two models never
  share one sentence.
- **Nothing leaves before it was inspected.** After the first step, `question.Request` has no personal data any more, so no later step can send it by mistake.
- **`Finish` comes after the last byte.** The caller never waits for our accounting. If there is no answer, `Ask` settles by itself.
- **The caller pays for what they got**: the model that answered, a repair, and the beginning of an answer that they left. Not for a model that failed before.
- **`Attempts` tells the whole story** of a request. It goes into the log and the trace.
- **A trace is made of the question without personal data.** What the model said is searched once more, because a model can make up a phone number.
