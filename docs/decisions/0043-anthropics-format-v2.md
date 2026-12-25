# 0043. Anthropic's format in both directions, with the original beside our own shapes

- **Version:** 2
- **Status:** Accepted

## Context

Programs such as Claude Code only speak Anthropic's Messages format. Anthropic's own models are best asked in it too: signatures of thoughts, marks for the provider's cache and tools that run at Anthropic do not
exist in OpenAI's format. The gateway knew OpenAI's format only ([0005](0005-provider-adapters-v1.md)), which said that a second adapter needs evidence. This is it.

Anthropic publishes [what Claude Code needs from a gateway](https://code.claude.com/docs/en/llm-gateway-protocol). The most important: pass on what you do not know, change no signature, do not hold back signs of
life, and keep the words of a refusal, because the program recognises by them what to leave out before it asks again.

## Decision

**New addresses:** `POST /v1/messages` and `POST /v1/messages/count_tokens`. They accept the key as `x-api-key` or as `Authorization`, and their errors have Anthropic's form. Nothing at the old addresses changes.

**One shape inside.** Guardrails, limits, routes and traces go on working with OpenAI's shapes only. A question in Anthropic's format is translated at the door.

**The original travels beside it.** If the model that is asked speaks Anthropic's format too, it gets the original, and its events go back as they came. Only three things are changed: the name of the model,
personal data in the question, and the same data in the answer. If the model speaks OpenAI's format, it gets the translation, and we make the events.

| Caller speaks | Provider speaks | What the provider gets |
|---|---|---|
| OpenAI's | OpenAI's | The question as it came, as before |
| OpenAI's | Anthropic's | A translation |
| Anthropic's | OpenAI's | A translation |
| Anthropic's | Anthropic's | The original |

So every route can mix both kinds, and a model of one kind can stand in for one of the other.

**The personal data of the original is hidden like that of our own shapes,** in every text of it, known or unknown. Codes such as signatures and pictures are left alone, because a changed one is worthless.

**Answers of these providers may take four minutes,** and not one ([0029](0029-whole-answers-from-streams-v1.md)). Claude thinks before it speaks, and writes whole files for a program. In return, one minute of
silence ends the request. The provider sends a sign of life when it has nothing to say.

## What a translation loses

- **From Anthropic's to OpenAI's format:** thoughts of earlier turns, how hard to think, marks for the cache, tools that run at Anthropic. A document or picture that cannot be translated is replaced by a sentence that
  says so, so that the model does not answer as if nothing had been sent.
- **From OpenAI's to Anthropic's:** `temperature`, `top_p`, `seed` and other settings that the format does not have. Anthropic's newest models refuse the first two. A request for several answers at once, or with
  recorded speech, is refused.
- **What a model of another provider thinks** is not shown to a caller with Anthropic's format. It would have no signature, and Anthropic would refuse it in the next turn. The caller gets a sign of life in its place.

## Alternatives considered

- **Only pass requests through to Anthropic.** Much less code. But then no guardrail sees them, no other model can stand in, and Claude Code could not use a cheaper model.
- **Only translate.** One way less. But every turn would lose signatures and cache marks, and with them quality and most of the saving of the provider's cache.
- **Our own shapes that can hold everything of both formats.** Every new field of either side would need a change here before anybody could use it.
- **Anthropic's own library for Go.** It is made for asking Anthropic. We also have to be asked, and to pass on what the library does not know yet.

## Consequences

- Two adapters now share one part that sends, measures time and explains failures.
- When a gateway stops, it waits up to 275 seconds for open answers and not 95.
- **Tokens from a provider's cache have two prices of their own,** one for reading them again and one for writing them down, because such programs read most of their text that way. This holds for every provider that tells these counts, in both formats. A text that Anthropic keeps for an hour and not for five minutes costs more to write down than we count.
- When an answer must follow a JSON schema, we check it and send it in our own events, so thoughts are missing there.
