# The platform grows and shrinks in Kubernetes

Written by `tests/kubernetes/run.py`. Commit `91f17b4`, one computer, Linux.

| What must hold | Result | Measured |
|---|---|---|
| Copies are added when callers come | yes | from 2 to 8 |
| Copies leave when callers have gone | yes | 2 at the end |
| No answer was lost or cut off | yes | 0 of 430,847 |
| A limit of 100 a minute is exact, whatever the number of copies | yes | [100, 100, 100, 100] |
| The ledger has every answer exactly once | yes | 431,247 rows for 431,247 answers |
| No service had to start again | yes | none |

Refused with "come back in a second": 0. Samples: `*.csv`.

| Limit tried at second | Gateways then | Answers by status |
|---|---|---|
| 15 | 2 | {'200': 100, '429': 200} |
| 75 | 2 | {'200': 100, '429': 200} |
| 165 | 5 | {'200': 100, '429': 200} |
| 275 | 8 | {'200': 100, '429': 200} |
