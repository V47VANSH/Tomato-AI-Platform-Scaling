# pipeline

Takes a checked request through its steps. This is where the rules of [routing](../routing/README.md) and [resilience](../resilience/README.md) meet the
[providers](../providers/README.md).

```
choose the models  ->  for each, in order:  may it be asked?  ->  ask it  ->  learn from the result
                              no: the next one          failed: again, the next one, or give up
```

| File, in reading order | Job |
|---|---|
| `pipeline.go` | `Ask`: the steps above. **Start here** |
| `choose.go` | What the name in a request means, and which models follow from it |
| `estimate.go` | How long question and answer will probably be |
| `permit.go` | May this model be asked now? Tells the breaker how it ended |
| `broken_models.go` | Tells the other gateways about a broken model, and listens to them |
| `watched_stream.go` | A streamed answer that reports its own end |
| `chaos.go` | The header with which tests let a provider fail |
| `problems.go` | What a caller is told when no other model could help |

## Worth knowing

- **An attempt ends when the answer ends**, not when it begins. A provider that breaks off in the middle has failed.
- **A break in the middle can be hidden from a caller who wants the whole answer**, because that caller has seen nothing yet. A streamed answer cannot be repaired: two models never
  share one sentence.
- **`Attempts` tells the whole story** of a request. It goes into the log, and later into the trace.
