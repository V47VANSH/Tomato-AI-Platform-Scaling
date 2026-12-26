# Results: what our claims rest on

**[Summary](summary.md)**: every kind of test, how many passed, and for which commit.

| File | Holds |
|---|---|
| `summary.md` | One line for each kind of test. Written by the program |
| `go.txt`, `python.txt`, `console.txt` | Unit and integration tests, with the name of every test |
| `browser.txt` | What people do in the console, in a real browser with the whole platform behind it |
| `contract.txt`, `chaos.txt` | The whole platform, seen by a caller, also while services are stopped |
| `privacy.txt` | The search for personal data on every disk and in every log |
| `mutation-go.txt`, `mutation-python.txt`, `mutation-sql.txt`, `mutation-console.txt`, `mutation-features.txt`, `mutation-lua.txt` | Mistakes made on purpose, and whether a test noticed them |
| `record.py` | Runs them and writes these files |

```
python tests/results/record.py
```

- Each file begins with the command, the commit and the computer. Below that is the complete output. Nothing is left out; only the folders of the computer are replaced by `<repository>` and `<home>`.
- At the end of each stage, whatever it has touched is recorded again. The others keep their commit. CI runs all of these tests for every change, and the longest once a week, but deletes its logs after some months.
- "Good" for the mutation tests means that every break was noticed or is listed in [`run.py`](../mutation/run.py), with the reason why nobody could notice it.
- Each file holds the newest run, also when it failed. The summary then says so.
- Load tests: [their runs](../load/runs/README.md), with every sample.
- The test data itself: [which values we test](../data-flow.md), [recorded answers of real providers](../../gateway/internal/providers/testdata/README.md), and the [examples of the contracts](../../contracts/README.md).
