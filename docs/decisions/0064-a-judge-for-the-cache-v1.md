# 0064. A second model decides whether two questions are the same

- **Version:** 1
- **Status:** Accepted
- **Amends:** [0009](0009-semantic-cache-safety-v1.md), which said that similarity is the last check

## Context

[Record 0009](0009-semantic-cache-safety-v1.md) wanted exact checks first (numbers, ids, negations) and similarity last. When we measured it, this was not enough. "Is it vegetarian?" and "Is it not vegetarian?" are 0.99 alike, "enable" and "disable" 0.97, while real paraphrases begin at 0.90. A list of words that must agree let nothing wrong through, but found only 6 of 40 paraphrases: then the cache is hardly more than a comparison of texts.

## Decision

**Similarity finds candidates, and a small logic model decides.** It is `nli-deberta-v3-small`, which has learned to say whether one sentence follows from another. Two questions are the same if each follows from the other, with at least 0.90. On our 160 pairs it found 45 of 65 paraphrases and let none of 95 near misses through ([how it was measured](../../platform/services/embedder/tests/same_question/README.md)). It runs beside the embedding model on our own processor and needs about 20 ms.

**Before that, everything that must be the same is compared exactly**, as one checksum: the team, the route, how sensitive the request is, the policies, everything before the last question, the settings of the request, the caller's `user`, and all words with digits.

**What asks about the caller is skipped.** "Where is my order?" has another answer for everybody. If the caller names no `user`, such questions do not use the cache. "How do I change my address?" is general and may. This answers the experiment that record 0009 left open.

**It takes 100 ms at most.** Then, or if a part is away, it is a miss. The same question again is found without any model.

**An answer from the cache costs nothing, but counts as a request**, and goes through the team's rules for answers again: a rule may be newer than the answer.

**Texts are kept no longer than the team's texts elsewhere** ([0060](0060-what-is-kept-v1.md)). A team that keeps no texts has no cache.

## Alternatives considered

- **Models that were made for "is this the same question?"** They were trained on questions of a forum, and were up to 0.98 sure of near misses.
- **A higher threshold.** Near misses reach 0.995.
- **Ask a large model.** Accurate, but it costs the time and money that the cache should save.

## Consequences

- The embedder needs about 300 MB more memory.
- A third of the paraphrases is still not found. That costs a request, and no wrong answer.
- The judge knows English best. Questions in Hindi often are a miss.
- When there are more than 5,000 answers in one place, the oldest go first, and not the longest unused: each hit would otherwise write into the database.
- The check of a sample of hits against fresh answers is still to come. It belongs to the comparison of models on real traffic.
