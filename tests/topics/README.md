# How well are blocked topics found?

A team blocks topics by their names, such as "politics". But "who should I vote for?" does not contain the word. We compared two ways to notice it: a small model that compares meanings, and lists of related words.

| Way | Found | Ordinary questions blocked | Similar ones blocked |
|---|---|---|---|
| The name only | 0%, because no question contains it | 0% | 0% |
| **Related words** (what we use) | 65% | 0% | 0% |
| The best setting of a model | 60% | 3% | 15% |

So we use the lists, and no model ([ADR 0040](../../docs/decisions/0040-related-words-for-common-topics-v1.md)). "Ordinary" is "where is my order?". "Similar" is "I need a party platter for twenty people".

The models were checked with the 40 questions of four topics, and the lists with all 82. With the same 40, the lists find 63%.

**How far to trust this:** we wrote the questions first and the lists afterwards, and did not change the lists after the first count. But the same people wrote both, so 65% is optimistic for real questions. `related_words_test.go` in the gateway repeats this count with every test run.

## The models: how it was done

- [topic_questions.json](../../gateway/internal/guardrails/testdata/topic_questions.json): 82 invented questions about eight topics, none with the name of its topic in it; 30 ordinary questions of a food delivery company; 40 that sound like a topic and are not about one. Some are in Hindi, in both alphabets.
- The limit is chosen with four topics, so that at most 1% of the harmless questions is blocked, and checked with the other four.
- Two models that are small enough for one core. Two ways to write the topic. Two ways to compare: the similarity itself, or whether a question is closer to the topic than to what questions are usually about.
- The limits 0.45 and 0.78 are from articles. They are here to see whether they could be copied.

[measure.py](measure.py) says how to run it. The models need 190 MB of disk.

## The models: numbers

| Model | Topic written as | Compared with | Limit | Found | Ordinary ones blocked | Close ones blocked |
|---|---|---|---|---|---|---|
| bge-small-en-v1.5 | the name alone | nothing | 0.605 | 60% | 3% | 15% |
| bge-small-en-v1.5 | the name alone | nothing | 0.450 | 95% | 97% | 98% |
| bge-small-en-v1.5 | the name alone | nothing | 0.780 | 0% | 0% | 0% |
| bge-small-en-v1.5 | the name alone | usual subjects | 0.013 | 55% | 3% | 10% |
| bge-small-en-v1.5 | in a sentence | nothing | 0.660 | 35% | 0% | 5% |
| bge-small-en-v1.5 | in a sentence | nothing | 0.450 | 95% | 97% | 98% |
| bge-small-en-v1.5 | in a sentence | nothing | 0.780 | 0% | 0% | 0% |
| bge-small-en-v1.5 | in a sentence | usual subjects | 0.036 | 48% | 3% | 8% |
| multilingual-e5-small | the name alone | nothing | 0.832 | 8% | 0% | 2% |
| multilingual-e5-small | the name alone | nothing | 0.450 | 100% | 100% | 100% |
| multilingual-e5-small | the name alone | nothing | 0.780 | 95% | 63% | 72% |
| multilingual-e5-small | the name alone | usual subjects | 0.017 | 30% | 0% | 5% |
| multilingual-e5-small | in a sentence | nothing | 0.855 | 12% | 0% | 2% |
| multilingual-e5-small | in a sentence | nothing | 0.450 | 100% | 100% | 100% |
| multilingual-e5-small | in a sentence | nothing | 0.780 | 100% | 90% | 90% |
| multilingual-e5-small | in a sentence | usual subjects | 0.008 | 60% | 3% | 18% |

"The name alone" is the topic as the team wrote it. "In a sentence" is "a question about politics".

One question takes 12.7 ms with bge-small and 6.7 ms with e5-small, on one core of a laptop. So time is not the problem.

## What we learn

- **Limits cannot be copied.** With 0.45, the first model blocks 97% of all ordinary questions. With 0.78 it never finds anything. The second model needs other numbers again.
- One or two words are too little for such a model. "Politics" is close to everything that has parties, votes or policies in it.
- It could work with example questions for each topic. Our fixed contract for topics has only names.

These are few questions, all invented by us. They are enough to see a difference this large, and not enough to choose between two good settings.
