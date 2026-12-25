# 0045. Embeddings, reranking and moderation pass through the same steps as chats

- **Version:** 1
- **Status:** Accepted

## Context

Teams need more than chats. A search needs **embeddings**, which turn a text into numbers so that similar texts can be found, and **reranking**, which sorts the texts that were found by how well they fit the question.
**Moderation** says whether a text is harmful. Without them in the gateway, a team would need keys of its own at a provider, and nobody would see what leaves Tomato and what it costs.

Their requests are simpler than chats: one question, one whole answer. OpenAI's format for embeddings and moderation is common. For reranking there is no standard, but most providers copy Cohere's.

## Decision

**New addresses:** `POST /v1/embeddings` and `POST /v1/moderations` in OpenAI's format, `POST /v1/rerank` in Cohere's: `query`, `documents`, `top_n`, and `results` in the answer.

**The same steps as a chat:** key, access list, personal data, budget, choice of the model, failover, ledger, trace. A request travels in the same shape, with a mark that says what it asks for. Fields that we do not know go
on to the provider.

**A route has models of one kind.** The console refuses anything else. For embeddings it must even be the same model at different providers: numbers that two models made of the same text cannot be compared, and a search
would silently find nonsense.

**There is no default.** A chat with an unknown model name goes to the team's default route. Here that would be a chat model, or for embeddings the wrong numbers. So a request must name a model or a route, and nothing stands
behind a named model.

**Numbers of tokens are refused as input.** Some libraries split the text into tokens themselves and send only their numbers. No guardrail can find a phone number in them.

**Blocked topics are not looked for.** They are about what somebody asks, and these texts are mostly documents that are being sorted.

## Alternatives considered

- **Pass the bytes through without reading them.** Less code, but personal data would leave, and nobody would know the cost.
- **A way of its own beside the pipeline.** Each new rule, such as the policies for guardrails, would have to be built twice, and one day one of them would be forgotten.
- **Translate every provider's own format.** Most offer one of the two above. Cohere's and Google's own addresses can be added as adapters when somebody needs them.

## Consequences

- LangChain sends numbers of tokens unless `check_embedding_ctx_length=False` is set. The refusal says why.
- A text with personal data gets other numbers than the original would: "[PHONE_1]" in place of the phone number. Both sides of a search go through the gateway, so they still fit together.
- An answer may have 32 MB. That is about 1,500 texts with 1,536 numbers each. Whoever needs more sends several requests.
