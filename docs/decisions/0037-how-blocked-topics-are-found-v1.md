# 0037. Find blocked topics by their words first, then by their meaning

- **Version:** 1
- **Status:** Accepted. The words are built; the meaning follows with the embedder ([0004](0004-local-embedding-model-v1.md)), after a measurement

## Context

A team names topics that its application must not talk about, such as "politics". The evaluators do the same through the test hook, and send only the names, without examples. Every request is checked, so the check must be quick.

## Decision

1. **Words.** A request is refused if a user's message contains the words of a topic, next to each other. Capitals, plurals, dashes, invisible signs and other alphabets make no difference. This takes about 0.6 ms for 20 topics and a message of 10 KB.
2. **Meaning.** If no word matches, our own embedder compares the message with the topics. So "who should I vote for?" can be recognised as politics. How similar is too similar is measured with our own questions, among them many
   harmless ones, and not copied from an article. If a name alone is not enough to tell them apart, this step stays off, and we say so.

Only what users say is checked. "Do not talk about politics" in a team's own instructions must not block every request. All user messages of the conversation count, not only the last, or a second message would get past the check.

The answer to a blocked request is 400 `blocked_topic`, and names the topic.

## Alternatives considered

- **A safety model on our own servers, such as Llama Guard.** Also recognises attempts to trick a model, which the brief does not ask for. It needs a graphics card or a large part of the 50 ms that we may add.
- **Ask a second, outside model in unclear cases.** The most exact, and it understands "do not talk about politics, but …". It adds 120 ms or more to these requests and sends them to one more company.
- **Words only.** Nothing to run, but every other way to say it gets through.

## Consequences

- Topics are plain text and never patterns, so nobody can slow us down or block everything with one.
- A sentence such as "I am not asking about politics" is refused too. Neither step understands "not".
- Answers are not checked: words of a stream that have left cannot be taken back.
- While the embedder is down, only the words are checked. The request goes on.
