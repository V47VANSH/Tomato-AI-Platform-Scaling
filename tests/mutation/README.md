# Mutation tests: do our tests notice a mistake?

Coverage only says that a line ran. These break the code on purpose, one small change at a time, and run the tests. A break that no test notices is a gap.

```
python tests/mutation/run.py go
python tests/mutation/run.py go --again report.txt    # only what an earlier report says was not noticed
python tests/mutation/run.py python
python tests/mutation/run.py sql          # or only the mistakes in some files: sql 0007 snapshot
python tests/mutation/run.py console      # who gets into the console, and what is saved
python tests/mutation/run.py features     # access lists, limits, tools, agents, prompts, refunds
python tests/mutation/run.py lua
python tests/mutation/run.py check        # one second: does every mistake of our own lists still fit into the code?
```

Everything happens in a temporary copy. On a PC with 16 cores and 16 GB most of them fit beside each other. The longest, Go, needs half an hour, and all of them together with the other tests 50 minutes. SQL, the console and the features need Docker.

| File | Job |
|---|---|
| `run.py` | Breaks, tests and reports. `ACCEPTED` lists the breaks that change nothing anybody could notice, each with its reason |
| `whole_gateway.py` | A second look at what the Go tool calls unnoticed: do the tests of the whole gateway notice it? |
| `sql_faults.py` | Mistakes in the row rules and the audit log, written by hand, because no tool knows SQL rules |
| `console_faults.py` | The same for the code behind the console: who gets in, with which rights, and what is saved |
| `feature_faults.py` | The same for each later feature, in SQL and in Python, together with the tests that must notice it |
| `lua_faults.py` | The same for the two scripts in Redis that count requests and money |

The newest results: [summary](../results/summary.md).

**A test that fails for another reason has noticed nothing.** Too many tests at once used up the memory of a PC, and later its free network ports. Tests that could not even connect then looked like
breaks that were noticed. So the Go tool gets few workers, and `run.py` does not count a test that had no connection: it waits two minutes and repeats it.
When you work on the same PC meanwhile, set `MUTATION_COPIES` and `MUTATION_WORKERS` to 1.

**A rule of the database is broken where it was written last.** Migrations stay as they are, so an older file can still hold a text that a later one has replaced. Breaking that changes nothing. Tests that compare the text of all
rules would still fail, so for these mistakes they do not count: only a test that sees somebody read or change too much does.

**Go keeps every broken version it has compiled**, 13 GB for all folders. So each folder has a build cache of its own, which is deleted with it, and your normal one stays small.

**An example of why this matters.** The file that measures how long a request took had 100% coverage. Still, a plus instead of a minus was not noticed, so every latency on
the dashboard could have been wrong.

When a break is not noticed, first ask what a user would see. If something, add a test for that. If nothing, the code may be unnecessary. Only then add it to `ACCEPTED`.
