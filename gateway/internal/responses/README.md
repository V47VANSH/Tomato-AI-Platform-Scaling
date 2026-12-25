# responses

Translates between OpenAI's newer Responses format and the shapes in [chat](../chat/README.md), for callers such as Codex ([decision](../../../docs/decisions/0044-openais-responses-format-v1.md)). There is no
network here.

| File, in reading order | Job |
|---|---|
| `shapes.go` | The format: a question, its items, and the parts of an item |
| `question.go` | A question becomes ours |
| `answer.go` | An answer in one piece, and what it repeats of the question |
| `stream.go` | Pieces of an answer become events |

## Worth knowing

- **Everything is an item:** a message, a thought, the call of a tool, its result. In the older format, a text and all calls that follow it are one message.
- **An answer is described twice:** by events while it grows, and once more as a whole in the last event. Both must say the same, and a test compares them.
- **A custom tool takes any text.** We offer it as a function with one text, so its input is only known when the call is complete, and arrives in one event.
