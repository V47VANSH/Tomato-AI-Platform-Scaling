# 0029. Ask every provider for a stream, also for a whole answer

- **Version:** 1
- **Status:** Accepted

## Context

A caller can ask for an answer word by word, or in one piece. A provider that streams shows within a second or two that it is working. One that prepares a whole answer shows
nothing until it has finished, so "still writing" and "stuck" look the same. The first version could therefore leave a stuck provider after 10 seconds for streamed answers,
but only after 60 for whole ones.

## Decision

The gateway always asks the provider for a stream. If the caller wants the answer in one piece, the gateway collects the pieces and sends them together.

- **10 seconds without a first word** end the attempt, in both cases, and the next model is asked.
- One attempt may take 60 seconds in all. **30 seconds after the request arrived, no new attempt begins**, so nobody waits longer than 90 seconds.
- A stream that breaks can always be repeated for a caller who wants a whole answer, because that caller has not seen anything yet.
- Fields that we do not know by name are joined by fixed rules, so that a provider's additions, such as Google's `thought_signature`, are not lost.

## Alternatives considered

- **Keep whole answers whole.** Simpler, but one stuck provider costs a caller a minute.
- **A shorter limit for whole answers.** It would also end long, healthy answers.
- **Ask a second provider after a few seconds and take the faster one.** The fastest, but it pays for two answers.

## Consequences

- **Cost:** a whole answer now takes the gateway as much work as a streamed one: a few hundred small pieces to read, not one large one. Memory is about the same, because the answer has to
  be held anyway to count and check it. The load tests measure both kinds.
- **Benefit under load:** a request that hangs holds its place for 10 seconds, not 60. Places run out first when a provider hangs.
- A healthy model that needs more than 10 seconds for its first word is skipped, for whole answers too.
- A provider must be able to stream. All that we use can.
