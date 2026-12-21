# 0005. Start from OpenAI-format endpoints, add native adapters only on evidence

- **Version:** 1
- **Status:** Accepted

## Context

Groq and OpenRouter use the OpenAI format. [Google also documents an OpenAI-compatible endpoint](https://ai.google.dev/gemini-api/docs/openai) for Gemini with streaming, function calling and structured output. The earlier plan had a hand-written Gemini adapter.

## Decision

One OpenAI-format adapter for all providers, plus a small set of declared differences per provider. A first experiment records real plain, streamed and tool-call responses from each. If Gemini's endpoint loses information we need, we write a native adapter behind the same interface.

## Alternatives considered

- **Native Gemini adapter first.** Full control, and the largest single piece of translation code, possibly for nothing.
- **A library such as LiteLLM.** Quick, but routing, fallback and accounting are the heart of this product, and we want to control them ourselves.

## Consequences

- Custom models work through the same adapter for free.
- Recorded responses become test fixtures, so provider quirks are caught without network calls.
