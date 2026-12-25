# 0044. OpenAI's Responses format is translated, and nothing is stored

- **Version:** 1
- **Status:** Accepted

## Context

OpenAI has a newer way to ask, `POST /v1/responses`. Its own programs, such as Codex, and newer agent libraries use it, some of them nothing else. Most other providers only know the older format, chat completions.

The newer format can also keep things at OpenAI: earlier answers, conversations, files, and tools that run there.

## Decision

**New address:** `POST /v1/responses`, for every model and route. A question is translated into our shapes at the door, and the answer back, whole or event by event. In between it is a request like any other, with the
same guardrails, limits, access lists and traces.

**Every provider is asked in the format it had before,** also OpenAI.

**Nothing is stored.** `store` counts as false, and the answer says so. A question that needs something stored is refused with a sentence that says what to send instead: `previous_response_id`, `conversation`,
`prompt`, `background` and references to items.

**Tools:** functions, and "custom" tools, which take any text instead of JSON. A custom tool becomes a function with one text, and its call is translated back, because most providers know no such tools. Its grammar
goes into the description, so a model may break it. Tools that run at OpenAI are left out, and the answer lists the tools that the model really had.

**What a model thinks** is passed on as text, if the provider tells it. In the next turn it is left out.

## Alternatives considered

- **Pass the original on to OpenAI,** as with Anthropic's format ([0043](0043-anthropics-format-v2.md)). There it was needed, because a changed thought is refused. Here it would add hidden thoughts between turns and
  OpenAI's own tools, for one provider. It can be added without a change for callers.
- **Store answers,** so that `previous_response_id` works. We would keep whole conversations of all teams for a comfort that programs do not need: they can send the conversation.
- **Ignore what we cannot do.** The model would then answer without the conversation, and nobody would know why.

## Consequences

- Programs for the newer format work with every provider. OpenAI's own Python library accepts our answers, with its strict check of types ([tests](../../tests/contract/README.md)).
- OpenAI's models think anew in each turn, because their hidden thoughts do not come back. That can cost quality in long tasks with tools.
- Tools such as OpenAI's web search do not work. Our own tools will take their place.
