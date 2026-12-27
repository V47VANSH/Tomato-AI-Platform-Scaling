# providers

Sends a chat request to an LLM provider and returns the answer in OpenAI's form, whichever provider it was.

There is one adapter for nearly all providers, because they offer OpenAI's format ([decision](../../../docs/decisions/0005-provider-adapters-v1.md)), and one for those that speak
Anthropic's ([decision](../../../docs/decisions/0043-anthropics-format-v2.md)).
Each has habits that would break a caller's program. The [recorded answers](testdata/README.md) show them, and this folder repairs them.

| File, in reading order | Job |
|---|---|
| `provider.go` | The interfaces: what the rest of the gateway may expect |
| `failure.go` | The nine ways an attempt can fail |
| `sender.go` | What both adapters share: sends a request, keeps the time limits, finds out why it failed |
| `openai_format.go` | The adapter for OpenAI's format |
| `stream.go` | Reads an answer in OpenAI's format piece by piece |
| `anthropic_format.go` | The adapter for Anthropic's format. The translation is in [anthropic](../anthropic/README.md) |
| `task.go` | Embeddings, reranking and moderation: one question, one whole answer |
| `web_service.go` | Web services that are no models: sends the call once ([decision](../../../docs/decisions/0049-web-services-v1.md)) |
| `differences.go` | Repairs what providers do differently |
| `google.go` | Gives Gemini the note that it wants in each tool call of another model |
| `groq.go` | Removes the fields of an earlier answer that Groq refuses in a question |
| `collect.go` | Puts the pieces together, for a caller who wants a whole answer |
| `merge.go` | How `collect.go` joins fields that we do not know by name |
| `refusal.go` | Reads an error, and decides whose fault it is |
| `connection.go` | The network settings that all providers share, and those of custom models |
| `addresses.go` | Where a custom model may be |

## Worth knowing

- **`Stream` returns only when the first word is there.** Until then the gateway can still ask another provider without the caller noticing.
- **The token count comes once, as the last piece**, also when the provider repeats it. Callers who did not ask for it do not get it; that is decided
  outside.
- **A caller sees a provider's message only when the request itself was wrong.** Other messages can describe our account.
- **Every provider is asked for a stream**, also for a whole answer ([decision](../../../docs/decisions/0029-whole-answers-from-streams-v1.md)). Only a stream shows early that a provider is alive.
- **A failure says what happened, not what to do.** That is the job of `internal/resilience`.
- **A custom model cannot lead us into our own network.** Its address is checked at the moment of connecting, after the name was looked up, and not only when somebody saved it. A name can point
  somewhere else a second later ([decision](../../../docs/decisions/0011-custom-models-and-mcp-v2.md)).
- **A streamed answer is read a few bytes past `[DONE]`.** Without that, Go opens a new connection for nearly every request.

`pretend_connection_test.go` replaces the network in the unit tests. What needs a real one is in [tests/providers](../../tests/providers/network_test.go).
