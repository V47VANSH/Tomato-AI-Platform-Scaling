# Mutation tests: do our tests notice a mistake?

Coverage only says that a line ran. These break the code on purpose, one small change at a time, and run the tests. A break that no test notices is a gap.

```
python tests/mutation/run.py go
python tests/mutation/run.py python
python tests/mutation/run.py sql
```

Everything happens in a temporary copy. Each takes between one and three minutes. SQL needs Docker.

| File | Job |
|---|---|
| `run.py` | Breaks, tests and reports. `ACCEPTED` lists the breaks that change nothing anybody could notice, each with its reason |
| `sql_faults.py` | Mistakes in the row rules and the audit log, written by hand, because no tool knows SQL rules |

| Part | Breaks | Noticed |
|---|---|---|
| Go, mock provider | 43 | 43 |
| Python, shared code and settings | 199 | 198, and one that changes nothing |
| SQL, row rules and audit log | 16 | 16 |

**An example of why this matters.** The file that measures how long a request took had 100% coverage. Still, a plus instead of a minus was not noticed, so every latency on
the dashboard could have been wrong.

When a break is not noticed, first ask what a user would see. If something, add a test for that. If nothing, the code may be unnecessary. Only then add it to `ACCEPTED`.
