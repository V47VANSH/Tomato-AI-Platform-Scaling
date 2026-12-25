# 0048. The gateway explains where a request would go

- **Version:** 1
- **Status:** Accepted

## Context

A route now has a strategy, rules for each model, data levels, conversations that stay, models that rest after failures and models that are slow at the moment. "Why did my request get this model?" has become hard to answer from the settings alone.
A trace answers it afterwards, for a request that was paid for.

## Decision

**A new address, `POST /v1/explain`.** It takes the body and the headers of `/v1/chat/completions`. It answers which models would be asked, in which order and why, which are left out and why, and who would answer at this moment. If the request would be refused, it says with
which words. That is a normal answer (200) and not an error.

**It goes the way of a real request**, through the same code, and stops before the first model is asked. The code that leaves out a model notes the reason right there. So the explanation cannot say something else than what happens.

**It is free.** No provider is asked, no budget is touched, and there is no trace.

**It needs the same key and the same rights as a question.** For a route that another team made, it shows only the model that would answer, because every real answer names that one too. It says how many others there are.

**The console has it on the page "Routes".**

## Alternatives considered

- **The control plane works it out.** It knows the settings, but not which models rest or are slow, and it would need the rules a second time in another language. The two would drift apart.
- **A field in every real answer.** It would cost time in every request, and it would lay open how routes are built.

## Consequences

- Budgets and rate limits are not part of it. Looking at them means counting.
- Each gateway measures speeds by itself, so two gateways can name a different order for "fastest first".
- Without the name of a conversation, "shared by weight" draws anew each time, as it does for real requests.
- Only chats can be explained, not embeddings, reranking or moderation.
