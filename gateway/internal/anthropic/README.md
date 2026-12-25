# anthropic

Translates between Anthropic's Messages format and the shapes in [chat](../chat/README.md), in both directions: some callers speak it, such as Claude Code, and some providers do
([decision](../../../docs/decisions/0043-anthropics-format-v1.md)). There is no network here.

| File, in reading order | Job |
|---|---|
| `shapes.go` | The format: a question, its messages, and the blocks that a message is made of |
| `question_in.go` | A caller speaks the format: their question becomes ours |
| `question_out.go` | A provider speaks it: our question becomes theirs, or the original goes on |
| `answer_in.go` | The provider's events become pieces of an answer |
| `answer_out.go` | Pieces of an answer become events, or a whole message |
| `whole.go` | Puts the provider's events together into the message for a caller who did not ask for a stream |
| `errors.go` | Refusals, and the status that an error in the middle of an answer stands for |

## Worth knowing

- **If both sides speak the format, nothing is translated.** The original goes on, and the events come back as they were, also those that we do not understand.
- **A token count is the sum so far,** and an event names only the counts that have changed.
- **What came from the provider's cache is not in `input_tokens`.** We add it, because the model has read it.
