# Do two questions ask the same?

The cache may give somebody the answer to another question only if both ask the same. A wrong answer is worse than none, so what counts is: **no wrong pair at all**, and then as many right ones as possible.

[The pairs](../../../../../tests/datasets/README.md) are invented: 65 that ask the same in other words, and 95 near misses such as "How do I enable it?" and "How do I disable it?".

| How to decide | Right pairs found | Near misses let through |
|---|---|---|
| Only how alike they are (`multilingual-e5-small`) | A right pair can be as low as 0.90 | A near miss can be as high as 0.995. No border separates them |
| Only the same words, without polite ones | 6 of the first 40 | 0 of the first 55 |
| `quora-distilroberta-base`, `quora-roberta-base`, made for exactly this question | – | Several: they are up to 0.98 sure of a near miss |
| `nli-deberta-v3-xsmall`, both directions | – | 0, but it is up to 0.56 sure of one |
| **`nli-deberta-v3-small`, both directions, 0.90 sure** | **45 of 65** | **0 of 95.** The highest is 0.13 |

25 of the right pairs and 40 of the near misses were written after the choice was made: 19 of 25 and 0 of 40.

**How long:** one pair takes 19 ms in the middle, and 24 ms at the 95th percentile, with two threads of a laptop's processor. Turning a question into numbers takes 5 ms. A near miss is usually clear after the first direction, and then takes half as long.

**How many are compared:** only the most similar one. We put 215 of these questions into one place and asked for the 65 others in other words. The right one was in the first place 63 times, and comparing the first two or three found 45, as many as comparing only the first.

**What it does not say:** 95 pairs without a mistake do not mean that there is never one. That is why numbers, names of routes and everything before the question must be the same as well.

Again: `uv run python tests/same_question/measure.py <folder with the judge>` in `platform/services/embedder`. The Dockerfile says where the files come from.
