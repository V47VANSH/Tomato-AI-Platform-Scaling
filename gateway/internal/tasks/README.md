# tasks

Embeddings, reranking and moderation: one question, one whole answer ([decision](../../../docs/decisions/0045-models-that-do-not-chat-v1.md)). The shape of a request is that of [chat](../chat/README.md), with the field
`Task` set. There is no network here.

| File | Job |
|---|---|
| `question.go` | Checks a question, and prepares it for a provider |
| `answer.go` | Checks an answer, counts its tokens, and prepares it for the caller |

## Worth knowing

- **All fields of a question are in `Unknown`.** The guardrails look there anyway, so they need to know nothing about tasks.
- **A trace shows the texts, and never the numbers** of an embedding.
