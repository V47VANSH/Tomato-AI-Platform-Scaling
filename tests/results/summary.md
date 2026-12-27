# Results of the tests

Written by `record.py`. What the tests do: [testing](../README.md).
Load tests: [runs](../load/runs/README.md).

| Question | Passed | Result | Seconds | Commit | Complete output |
|---|---|---|---|---|---|
| Do the gateway and the mock provider do what they should, also when many requests come at once? | 1529 | good | 103 | `d5aadbf` | [go.txt](go.txt) |
| Do the control plane and its database do what they should? | 1394 | good | 257 | `d5aadbf` | [python.txt](python.txt) |
| Do the parts of the console do what they should, each one alone? | 303 | good | 1 | `d5aadbf` | [console.txt](console.txt) |
| Can people do their work in the console, in a real browser and with the whole platform behind it? | 93 | good | 114 | `d5aadbf` | [browser.txt](browser.txt) |
| Does OpenAI's own library work through the proxy and both gateways? | 34 | good | 19 | `d5aadbf` | [contract.txt](contract.txt) |
| Do callers still get answers while one service after the other is stopped? | 16 | good | 776 | `d5aadbf` | [chaos.txt](chaos.txt) |
| Is a customer's personal data anywhere in the platform after their request? | 5 | good | 138 | `d5aadbf` | [privacy.txt](privacy.txt) |
| Do the tests notice small mistakes in the Go code? | 2727 | good | 2224 | `27b08b9` | [mutation-go.txt](mutation-go.txt) |
| The same for the rules in Python | 1646 | good | 1447 | `d6425dc` | [mutation-python.txt](mutation-python.txt) |
| The same for the rules inside the database | 117 | good | 2402 | `2b6b840` | [mutation-sql.txt](mutation-sql.txt) |
| The same for the code behind the console: who gets in, and what is saved | 138 | good | 841 | `2b6b840` | [mutation-console.txt](mutation-console.txt) |
| The same for access lists, limits, tools, agents, prompts and refunds | 120 | good | 1200 | `27b08b9` | [mutation-features.txt](mutation-features.txt) |
| The same for the scripts in Redis that count requests and money | 45 | good | 271 | `2b6b840` | [mutation-lua.txt](mutation-lua.txt) |
