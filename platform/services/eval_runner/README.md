# eval_runner

Asks the questions of a data set with several versions of a prompt and several models, and scores the answers ([decision](../../../docs/decisions/0066-evaluations-v1.md)).

**A comparison on its way:** somebody starts it in the console, which writes it into the database. A worker here takes it. It gets a pass from the control plane, in the name of whoever has started it, and asks the gateway one question after the other. So their access, their limits and all guardrails count, and none of these rules is here. Each answer is scored and stored at once. If this program stops in the middle, another one goes on after a minute and asks nothing twice.

| File, in reading order | Job |
|---|---|
| `src/eval_runner/runner.py` | Takes one comparison after the other. **Start here** |
| `src/eval_runner/scoring.py` | Is an answer right? By its text, by its fields, or by what a model says |
| `src/eval_runner/gateway.py` | Asks models, and waits politely when live requests go first |
| `src/eval_runner/storage.py` | All SQL |
| `src/eval_runner/settings.py`, `__main__.py` | The settings, and the start. Port 8400 only says that it runs |

Its database user `eval_runner` can read questions and write results. It cannot start a comparison, read the text of a prompt, or change a question.

The tests with a real database are [beside those of the control plane](../control_plane/tests/integration/database/test_evaluations.py), because a comparison goes through the two services.
