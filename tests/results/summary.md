# Results of the tests

Written by `record.py`. What the tests do: [testing](../README.md).
Load tests: [runs](../load/runs/README.md).

| Question | Passed | Result | Seconds | Commit | Complete output |
|---|---|---|---|---|---|
| Do the gateway and the mock provider do what they should, also when many requests come at once? | 502 | good | 24 | `69a1418` | [go.txt](go.txt) |
| Do the control plane and its database do what they should? | 405 | good | 42 | `69a1418` | [python.txt](python.txt) |
| Does OpenAI's own library work through the proxy and both gateways? | 12 | good | 6 | `69a1418` | [contract.txt](contract.txt) |
| Do callers still get answers while one service after the other is stopped? | 8 | good | 233 | `69a1418` | [chaos.txt](chaos.txt) |
| Do the tests notice small mistakes in the Go code? | 494 | good | 224 | `69a1418` | [mutation-go.txt](mutation-go.txt) |
| The same for the rules in Python | 449 | good | 357 | `69a1418` | [mutation-python.txt](mutation-python.txt) |
| The same for the rules inside the database | 41 | good | 315 | `84c522c` | [mutation-sql.txt](mutation-sql.txt) |
