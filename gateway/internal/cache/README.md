# cache

Keeps answers, and gives them to the next one of the same team who asks the same.

```
question  ->  may it use the cache?  ->  its place  ->  the same words there?  ->  the one most alike  ->  is the judge sure?  ->  the kept answer
              no: "bypass"               nothing there: miss    yes: that answer     none: miss             no: miss
```

| File, in reading order | Job |
|---|---|
| `question.go` | Which requests can use the cache at all, and the **place** of a question. **Start here** |
| `words.go` | The words of a question without the polite ones, its numbers, and whether it is about the caller |
| `cache.go` | `Find` and `Keep`: the steps above, their time limit, and the pauses after a failure |
| `database.go` | The answers in Postgres |
| `embedder.go` | Asks our own small models, which run in the [embedder](../../../platform/services/embedder/README.md) |

## Worth knowing

- **A place is everything that must be exactly the same**, as one checksum: the route, how sensitive the request is, the policies of the team, everything before the last question, the settings of the request, and every word with a digit in the question. So order 1042 and order 1043 never meet.
- **Being alike is not enough.** "Is it vegetarian?" and "Is it not vegetarian?" are 0.99 alike. A second model, the judge, has to be 90% sure that each of the two questions follows from the other. [How it was measured](../../../platform/services/embedder/tests/same_question/README.md).
- **Most hits need no model:** the same words are found with one question to the database.
- **It never holds up a request.** After 100 ms, or if anything fails, it is a miss. A slow processor can get [more](../startup/README.md#settings). After a failure nobody asks that part for one second. While our models rest, the same words are still found.
- **Only one search in each gateway asks our models at a time.** The others are a miss at once. The models have few cores, so with many callers waiting for them would take longer than it saves.
- **Answers are written after the last byte**, one after the other. If 1,000 wait, the next ones are not kept.
- **What must not be shared is decided in two places:** by the form of the request here, and by what was found in it (personal data, secrets, policies) in [pipeline](../pipeline/README.md), `cached.go`.

Why: [ADR 0009](../../../docs/decisions/0009-semantic-cache-safety-v1.md) and [ADR 0064](../../../docs/decisions/0064-a-judge-for-the-cache-v1.md).
