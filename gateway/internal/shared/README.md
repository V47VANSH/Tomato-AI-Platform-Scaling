# shared

What gateways hear through Redis: `shared.go` for messages, `conversations.go` and `levels.go` for what is remembered about conversations.

| Name in Redis | Holds | Written by |
|---|---|---|
| `tomato:settings` | The sealed copy of the settings | The control plane |
| `tomato:settings:changed` | A message: "ask for newer settings" | The control plane |
| `tomato:model:broken` | A message: "nobody should ask this model for so long" | A gateway whose breaker opened |
| `tomato:conversation:…` | Which model answered a conversation last. The name is a hash, and it is forgotten after an hour at most | A gateway whose route keeps conversations with their model |
| `tomato:level:…` | How sensitive a conversation, or something that a tool has said, is. The name is a fingerprint, and it is forgotten after 30 days ([decision](../../../docs/decisions/0058-the-level-stays-with-the-conversation-v1.md)) | The gateway for tools |

**Everything but the levels only makes things quicker.** Without Redis, a gateway asks for new settings every ten seconds and finds broken models by itself. So no request ever waits for these: `TellBroken` puts a message into a line of 64 and returns, and when the line is full, the message is dropped.

It also opens the connections to Redis for all other parts: up to 100 for each gateway. An address such as `redis://redis:6379/0?pool_size=20` can name another number.

The tests use miniredis, a small Redis inside the test program. It can be switched off and on in the middle of a test.
