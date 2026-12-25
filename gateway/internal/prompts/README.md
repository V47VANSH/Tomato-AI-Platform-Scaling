# prompts

Puts a saved prompt in front of a request that names one.

```
tomato.prompt: name, label or version, variables  ->  which version?  ->  fill in the variables  ->  its messages + those of the caller
                                                      not there: 400       one is missing: 400
```

| File | Job |
|---|---|
| `prompts.go` | `Use` changes the request and returns the id of the version, which the trace keeps |

## Worth knowing

- **It runs before everything else**, right after the request was read. So guardrails, limits and the cache see the whole text and not only the caller's part.
- **No question to a database:** the texts come with the settings and are in memory ([config](../config/README.md), `prompts.go`).
- **What a caller says too much is ignored**, and the settings of a prompt count only where the caller says nothing. Else a release could break programs.
- **Values are filled in once.** `{{tone}}` inside a value stays these eight letters.

Why: [ADR 0065](../../../docs/decisions/0065-saved-prompts-v1.md).
