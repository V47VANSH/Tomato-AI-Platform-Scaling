# Results of the tests

Written by `record.py`. What the tests do: [testing](../README.md).
Load tests: [runs](../load/runs/README.md).

| Question | Passed | Result | Seconds | Commit | Complete output |
|---|---|---|---|---|---|
| Do the gateway and the mock provider do what they should, also when many requests come at once? | 1453 | good | 114 | `26ad205` | [go.txt](go.txt) |
| Do the control plane and its database do what they should? | 1361 | good | 246 | `26ad205` | [python.txt](python.txt) |
| Do the parts of the console do what they should, each one alone? | 297 | good | 5 | `0b331cb` | [console.txt](console.txt) |
| Can people do their work in the console, in a real browser and with the whole platform behind it? | 89 | good | 100 | `0b331cb` | [browser.txt](browser.txt) |
| Does OpenAI's own library work through the proxy and both gateways? | 34 | good | 22 | `0b331cb` | [contract.txt](contract.txt) |
| Do callers still get answers while one service after the other is stopped? | 16 | good | 969 | `0b331cb` | [chaos.txt](chaos.txt) |
| Is a customer's personal data anywhere in the platform after their request? | 5 | good | 15 | `0b331cb` | [privacy.txt](privacy.txt) |
| Do the tests notice small mistakes in the Go code? | 2653 | good | 1739 | `0b331cb` | [mutation-go.txt](mutation-go.txt) |
| The same for the rules in Python | 1593 | good | 1555 | `0b331cb` | [mutation-python.txt](mutation-python.txt) |
| The same for the rules inside the database | 117 | good | 1297 | `0b331cb` | [mutation-sql.txt](mutation-sql.txt) |
| The same for the code behind the console: who gets in, and what is saved | 138 | good | 597 | `26ad205` | [mutation-console.txt](mutation-console.txt) |
| The same for access lists, limits, tools, agents, prompts and refunds | 99 | good | 992 | `0b331cb` | [mutation-features.txt](mutation-features.txt) |
| The same for the scripts in Redis that count requests and money | 43 | good | 372 | `0b331cb` | [mutation-lua.txt](mutation-lua.txt) |
