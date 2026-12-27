# mockprovider

A pretend LLM provider for tests: it speaks the OpenAI format and always behaves in a known way.

Start it from `gateway/` with `go run ./cmd/mockprovider`, then open http://localhost:8900/health.

| Address | Does |
|---|---|
| `POST /v1/chat/completions` | Answers in the OpenAI format, whole or streamed |
| `POST /v1/messages`, `/v1/messages/count_tokens` | The same in Anthropic's format, always streamed. It has the models `mock-ok`, `mock-tool-call`, `mock-error-500`, `mock-echo`, which repeats the question, and `mock-refuses`, which does not know a field |
| `POST /v1/embeddings`, `/v1/rerank`, `/v1/moderations` | Counts words: texts with the same words are similar, and "attack" is harmful. Any model name works |
| `/mcp`, `/mcp-with-key` | A pretend shop with three tools: `find_order` reads, `cancel_order` destroys, and `write_note` says nothing about itself. The second address wants the key `invented-tool-key` |
| `GET /mock/requests` | Lists the chat requests it received, oldest first |
| `DELETE /mock/requests` | Clears that list |
| `GET /health` | Says it is running |

The model name in the request chooses the behaviour, so tests can run at the same time without sharing a setting:

| Model | Behaviour |
|---|---|
| `mock-ok` | Says "This is a fixed answer from the mock provider." |
| `mock-long` | Says the same 350 times, which takes about a minute. For tests that interrupt an answer. The gateway itself ends it after 60 seconds, as [every try](../../../docs/decisions/0029-whole-answers-from-streams-v1.md) |
| `mock-20-seconds` | Says the same 110 times: an answer as long as [the capacity plan](../../../docs/operations-v5.md#capacity-plan) expects. For load tests |
| `mock-tool-call` | Calls the first tool in the request with the arguments `{"mock_argument": "mock value"}`. When the last message is a tool's result, it answers in words, so an agent's loop ends |
| `mock-support` | Helps a customer of Tomato: it calls `read_orders`, then `refund` for the items that the customer names, and says what came out. For tests of the support chat |
| `mock-error-429` | "Too many requests", with `Retry-After: 1` |
| `mock-error-500` | "Internal error" |
| `mock-timeout` | Says nothing until the caller gives up, so it works with any time limit |
| `mock-breaks-midway` | Sends half of the answer, then cuts the connection |
| anything else | 404, so a wrong name in a test is noticed |

One word, or one piece of a tool call, counts as one token, so a test can work out the usage itself.

## The list of requests

It proves what reached a provider, such as that no phone number did. Each entry has the exact text of the body and all headers, but the caller's key is
replaced by `[hidden]`. The list grows until it is cleared: dropping old entries silently could make such a proof wrong. Clear it between tests.

## Files, in reading order

| File | Job |
|---|---|
| `server.go` | Connects each address to the function that answers it |
| `chat.go` | Reads a chat request and picks a behaviour from the model name |
| `answer.go` | Prepares what is said, and counts tokens |
| `tool_call.go` | Prepares an answer that calls a tool |
| `support.go` | The pretend support agent |
| `plain_answer.go` | Sends the whole answer at once |
| `streamed_answer.go` | Sends the same answer word by word |
| `failures.go` | The four ways to fail |
| `request_log.go` | Remembers every chat request, shows the list and clears it |
| `openai_format.go` | The shapes of requests, answers and errors |
| `anthropic_format.go` | The answers in Anthropic's format |
| `task.go` | Embeddings, reranking and moderation |
| `tools.go` | The pretend shop |
| `timing.go` | When each word is due, and waiting for it |
| `sending.go` | Sends JSON and errors |
| `settings.go` | Reads the settings below |

Each `_test.go` file here is a unit test of the file it is named after. Tests about time use a pretend clock, so none of them waits. What only shows on a
real connection, or when the program starts, is tested in [tests/mockprovider](../../tests/mockprovider/program_test.go).

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `MOCK_PROVIDER_ADDRESS` | `127.0.0.1:8900` | Where it listens. The default can be reached only from the same computer |
| `MOCK_PROVIDER_FIRST_WORD_DELAY` | `200ms` | Time before the first word |
| `MOCK_PROVIDER_WORD_DELAY` | `20ms` | Time between words |
