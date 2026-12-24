# Results of the tests

Written by `record.py`. What the tests do: [testing](../README.md).
Load tests: [runs](../load/runs/README.md).

| Question | Passed | Result | Seconds | Commit | Complete output |
|---|---|---|---|---|---|
| Do the gateway and the mock provider do what they should, also when many requests come at once? | 906 | good | 119 | `208d656` | [go.txt](go.txt) |
| Do the control plane and its database do what they should? | 509 | good | 48 | `8e860e1` | [python.txt](python.txt) |
| Does OpenAI's own library work through the proxy and both gateways? | 19 | good | 11 | `4d6a0c3` | [contract.txt](contract.txt) |
| Do callers still get answers while one service after the other is stopped? | 16 | good | 872 | `4d6a0c3` | [chaos.txt](chaos.txt) |
| Is a customer's personal data anywhere in the platform after their request? | 5 | good | 4 | `dd16620` | [privacy.txt](privacy.txt) |
| Do the tests notice small mistakes in the Go code? | 1122 | good | 1065 | `8e860e1, bb3b621` | [mutation-go.txt](mutation-go.txt) |
| The same for the rules in Python | 488 | good | 264 | `4895fde` | [mutation-python.txt](mutation-python.txt) |
| The same for the rules inside the database | 82 | good | 802 | `208d656 for 5 calls, 8e860e1 for 1 calls` | [mutation-sql.txt](mutation-sql.txt) |
| The same for the scripts in Redis that count requests and money | 32 | good | 178 | `4d6a0c3` | [mutation-lua.txt](mutation-lua.txt) |
