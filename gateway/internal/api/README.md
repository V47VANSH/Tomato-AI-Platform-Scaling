# api

The gateway's face to the outside: addresses, headers and bytes. What to do with a request is decided in [pipeline](../pipeline/README.md).

| File, in reading order | Job |
|---|---|
| `server.go` | Every address, the health checks, and what runs around each call |
| `exchange.go` | One call: sends the answer or the error, and collects the log line |
| `chat.go` | `POST /v1/chat/completions`, step by step |
| `messages.go` | `POST /v1/messages` and `/v1/messages/count_tokens`, for callers with Anthropic's format such as Claude Code |
| `responses.go` | `POST /v1/responses`, for callers with OpenAI's newer format such as Codex |
| `labels.go` | The header `X-Tomato-Labels` |
| `task.go` | `POST /v1/embeddings`, `/v1/rerank` and `/v1/moderations` |
| `services.go` | `/v1/services`: calls of web services that are no models ([decision](../../../docs/decisions/0049-web-services-v1.md)) |
| `streamed.go` | Passes an answer on word by word |
| `shadows.go` | Copies of some requests for a model that is tried out, after their callers have the answer ([decision](../../../docs/decisions/0069-shadows-and-shares-v1.md)) |
| `trace.go` | Adds the status and the times to the trace of a request |
| `explain.go` | `POST /v1/explain`: which models a request would go to, and why |
| `try_checks.go` | What checks would find in texts, without asking anybody |
| `models.go` | `GET /v1/models` |
| `test_hooks.go` | The evaluators' two addresses, which exist only when they are switched on |

## Worth knowing

- **Cheap checks come first.** A request that will be refused should cost little: a free place, the key, the team's share, and only then the body.
- **Every read and write has a time limit.** A caller who reads nothing cannot hold a place for ever. The limit is removed afterwards, because the connection is used again.
- **After status 200, only an event can report a failure.** Without `[DONE]` a program knows that the answer is not whole.
- **What a request cost is settled after its last byte**, by `answer.Finish`. Its trace follows.
- **The log never holds text of a conversation, a key or an address somebody typed.** It names the request, team, key id, attempts, tokens and time.
