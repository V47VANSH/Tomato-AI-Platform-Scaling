# 0004. Run the embedding model ourselves

- **Version:** 1
- **Status:** Accepted

## Context

A semantic cache needs a vector for each new question. Calling a provider adds a network trip to every request, spends a small free quota, and sends text out before we know whether a provider is needed at all.

## Decision

A small service runs a 384-dimension model on the CPU. The candidates are `bge-small-en-v1.5` and `multilingual-e5-small`; an experiment picks one on speed, near-miss separation and Hindi. Both have 384 dimensions, so the table does not depend on the result.

## Alternatives considered

- **Gemini embeddings.** Better quality and nothing to host, but the costs above fall on the hot path.
- **Exact-match cache only.** Simple and safe, but the brief requires an embedding-based cache.

## Consequences

- One more service, with a few hundred MB of memory.
- If it is slow or down, requests continue as cache misses.
- The threshold must be measured for the chosen model, not copied from an article.
