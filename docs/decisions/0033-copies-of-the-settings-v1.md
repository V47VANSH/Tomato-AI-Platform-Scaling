# 0033. How new settings and broken models reach every gateway

- **Version:** 1
- **Status:** Accepted

## Context

[0012](0012-settings-refresh-v1.md) decided that gateways hear of new settings through Redis, and can start from a copy while the control plane is down. [0008](0008-circuit-breaker-and-chaos-v1.md)
decided that they tell each other about broken models. Neither says who sends the message, how the copies are protected, or what a message may do.

A copy decides which keys work. Whoever could change it could give themselves a key.

## Decision

**The control plane looks at its one settings version twice a second.** When it is new, it stores a copy in Redis and sends a message, both or neither. It stores the copy again every minute, because Redis can
lose it. No other code has to remember to announce a change.

**The message carries no settings.** It only makes a gateway ask the control plane. So a false message can cost a question, and nothing else.

**The whole copy is sealed** with AES-256-GCM: nobody without the key can read it, and any change to it is noticed. Each gateway keeps its own sealed copy on disk. A gateway that has no settings asks
the control plane first, then takes the copy in Redis, then the one on disk. One that has settings never goes back to a copy.

**A broken model is told with a duration**, not with a time, because the clocks of two computers differ. The receiver opens its breaker for that long, at most 5 minutes, and does not tell anybody else. Failures by the
chaos header are never told.

## Alternatives considered

- **Announce in the code of each change.** Saves the look twice a second, but one forgotten place means a revoked key that works for ten more seconds. A trigger in Postgres (`LISTEN/NOTIFY`) avoids both and needs a
  connection of its own that must be watched; the look costs one small query.
- **Encrypt only the credentials inside the copy.** Hides them, but somebody could still add a key or raise a budget.
- **Send the settings in the message.** Saves a question, but the message then needs the same protection, and a gateway that misses one is behind.

## Consequences

- A revoked key stops working on two gateways within 0.2 seconds of the command, measured with all services on one computer. If Redis is down, it takes up to ten seconds.
- Somebody who can write to Redis can put back an older sealed copy. It is used only by a gateway that starts while the control plane is down, and only until the control plane is back.
- The control plane and all gateways need the same `TOMATO_ENCRYPTION_KEY`. After a change of the key, old copies are ignored, and new ones are written within a minute.
- Two new libraries in each language: a Redis client, `go-redis` and `redis-py`, both by Redis itself; `cryptography` for Python (Go has the method built in); and `miniredis`, a small Redis inside the Go tests.
