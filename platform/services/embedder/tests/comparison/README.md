# Which small model

`uv run python compare.py <folder> <folder>` asks each model the same questions in [cases.json](cases.json): 12 short rules of an invented company, and 22 questions about them.

Both are from Hugging Face, in the form int8 for ONNX: [multilingual-e5-small](https://huggingface.co/Xenova/multilingual-e5-small) and [bge-small-en-v1.5](https://huggingface.co/Xenova/bge-small-en-v1.5). Measured on a laptop, with two processor cores for the model.

| | multilingual-e5-small | bge-small-en-v1.5 |
|---|---|---|
| The right rule is the best one, English | 10 of 12 | 10 of 12 |
| Hindi | **3 of 6** | 1 of 6 |
| Hindi in Latin letters | **3 of 4** | 2 of 4 |
| It is among the best three | **21 of 22** | 16 of 22 |
| One question, in the middle and at the 95th percentile | 3.7 ms, 4.3 ms | 4.3 ms, 4.8 ms |

**We use the first one.** A search gives a model five passages, so "among the best three" counts most.

What else came out:

- **The likeness has to be read with care.** For the right rule it is 0.73 or more, in the middle 0.82. For a question about something else it is still 0.69 to 0.79. A border at 0.77 keeps 21 of 22 right rules, and one at 0.79 only 19.
- **Likeness alone cannot say that two questions are the same.** Pairs that mean the same have 0.94 to 0.97, and near misses such as "order 1042" and "order 1043" have 0.93 to 0.97. A cache needs more than this number.

22 questions are few. They are enough to choose between two models, and no proof of how good a search is.
