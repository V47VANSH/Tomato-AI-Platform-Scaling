# chat

The shapes of OpenAI's chat format, and nothing else. Every other part of the gateway speaks in these shapes.

The gateway names only the fields it looks at. Everything else is kept unread in a field called `Unknown` and written back at the same place, because
providers add fields all the time and some, such as Google's `thought_signature`, must come back in the next turn.

| File, in reading order | Job |
|---|---|
| `request.go` | What a caller sends |
| `request_check.go` | The mistakes we refuse ourselves, and how we explain them |
| `answer.go` | A whole answer, and the pieces of a streamed one |
| `task.go` | What a request asks for if it is not a chat |
| `call.go` | A call of a web service, and which calls are approved |
| `original.go` | A question and an answer as they are in Anthropic's format, carried along beside our shapes |
| `errors.go` | Every refusal a caller can get |

`answer_test.go` reads all [recorded answers](../providers/testdata/README.md) of real providers and proves that nothing in them is lost.
