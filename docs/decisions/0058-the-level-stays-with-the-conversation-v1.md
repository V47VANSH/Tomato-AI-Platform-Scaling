# 0058. What a sensitive tool said stays sensitive for the whole conversation

- **Version:** 1
- **Status:** Accepted

## Context

A model has a data level: the most sensitive data that may be sent there ([0047](0047-data-levels-v1.md)). Until now the caller said how sensitive a question is. But an agent asks a tool, gets a contract, and puts it into its next question. It does not know that the contract is confidential, and neither did we.

## Decision

**A tool server says how sensitive its answers are.** A knowledge base has this level already, and the most sensitive one in it counts for a combined base. For other servers the team that owns them sets it.

**The gateway for tools notes the level before it hands out the answer,** for 30 days, in two ways:

- for the conversation, if the caller names one in `X-Tomato-Session`
- for the text itself, by a fingerprint that only we can make

**A question to a model counts at least as sensitive** as its conversation, and as every answer of a tool that comes back in it. Models that may not read this are left out, and a named one is refused with the reason. The same holds for the next tool: what came from a confidential document does not go to a server for internal data.

**If we cannot remember, nothing gets out.** If Redis does not take the note, the caller gets an error and no answer. If Redis does not answer a question about a conversation, the conversation counts as sensitive as anything that a tool of the company can say. A company without sensitive tools notices nothing.

## Alternatives considered

- **Tell the caller the level, and trust them to send it along.** Simple, and one forgetful program is enough.
- **Let another model judge how sensitive each question is.** It also finds what somebody types in. It takes time and money for every question, and it is sometimes wrong. A policy can do it where it is worth that.
- **Look for parts of a sensitive text in every question.** It would find a quoted sentence. It would also find "Dear customer", and refuse questions that nobody understands.

## Consequences

- **A program that names no conversation and rewrites an answer is not recognised.** Our own agents always name it. The page of such a server asks everybody who connects a program to do it.
- A conversation never becomes less sensitive. Whoever has something else to ask begins a new one.
- Questions with a conversation, or with answers of tools, cost one more visit to Redis, together with nothing else. Others cost nothing.
- After a change of our own encryption key, old conversations are forgotten.
