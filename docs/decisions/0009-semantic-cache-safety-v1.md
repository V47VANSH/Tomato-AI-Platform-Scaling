# 0009. A cache hit must pass exact checks before the similarity check

- **Version:** 1
- **Status:** Accepted

## Context

"Refund order 1042" and "refund order 1043" are nearly identical as vectors and must never share an answer. A wrong cached answer costs more than a miss.

## Decision

**The cache is off until a team turns it on.** In [one study](https://arxiv.org/html/2502.03771v5), a similarity threshold of 0.99 still gave wrong answers in 1.7% of requests after 150,000 samples, so no threshold is safe alone.

Similarity is the last check. Team and fingerprint must match exactly, and numbers, ids, dates and negations must be equal. The end user's id, when the caller sends one, is part of the fingerprint. A route can be marked as personal, for refunds, orders and accounts, and is then never cached; agents always skip the cache. Requests with tools, personal data, chaos or explicit temperature above 0.3 are never cached. When temperature is not given, the request is cacheable.

One team's chatbot shares a single fingerprint for all its first questions, so that set can grow large. It is limited to 5,000 live entries per team and fingerprint, removing the longest unused first. The search then stays exact and its time stays bounded.

## Alternatives considered

- **High threshold alone.** No threshold separates order 1042 from 1043.
- **Ask an LLM whether the questions match.** Accurate, but it costs the time and money the cache should save.
- **Skip caching when temperature is missing.** OpenAI's default is 1, so almost nothing would ever be cached.

## Consequences

- Teams made by the evaluators' test hook have the cache on, because the hook offers no way to turn it on and the brief requires the feature.
- "Where is my order?" from two customers looks identical. If a caller sends no user id and does not mark its route, the cache could mix them. An experiment measures whether such questions can be recognised and skipped.
- A sample of hits is checked against fresh answers, and the wrong-hit rate is shown.
- The hit rate is lower than a naive cache would show. That is intended.
- A set of near-miss pairs is a permanent test and must show zero wrong hits.
- If hit rates show that 5,000 is too few, the next step is an approximate index with iterative filtering, accepting that it may miss some matches.
- Teams wanting varied answers set a temperature or `X-Tomato-Cache: bypass`.
