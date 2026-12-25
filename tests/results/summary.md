# Results of the tests

Written by `record.py`. What the tests do: [testing](../README.md).
Load tests: [runs](../load/runs/README.md).

| Question | Passed | Result | Seconds | Commit | Complete output |
|---|---|---|---|---|---|
| Do the gateway and the mock provider do what they should, also when many requests come at once? | 940 | good | 102 | `88c3cc4` | [go.txt](go.txt) |
| Do the control plane and its database do what they should? | 970 | good | 85 | `f5b33fa` | [python.txt](python.txt) |
| Do the parts of the console do what they should, each one alone? | 230 | good | 1 | `f5b33fa` | [console.txt](console.txt) |
| Can people do their work in the console, in a real browser and with the whole platform behind it? | 53 | good | 25 | `f5b33fa` | [browser.txt](browser.txt) |
| Does OpenAI's own library work through the proxy and both gateways? | 19 | good | 8 | `f5b33fa` | [contract.txt](contract.txt) |
| Do callers still get answers while one service after the other is stopped? | 16 | good | 812 | `d7fb84e` | [chaos.txt](chaos.txt) |
| Is a customer's personal data anywhere in the platform after their request? | 5 | good | 6 | `f5b33fa` | [privacy.txt](privacy.txt) |
| Do the tests notice small mistakes in the Go code? | 1162 | good | 721 | `d7fb84e` | [mutation-go.txt](mutation-go.txt) |
| The same for the rules in Python | 1062 | good | 807 | `d7fb84e` | [mutation-python.txt](mutation-python.txt) |
| The same for the rules inside the database | 123 | good | 1095 | `e92f6fa` | [mutation-sql.txt](mutation-sql.txt) |
| The same for the code behind the console: who gets in, and what is saved | 142 | good | 231 | `f5b33fa` | [mutation-console.txt](mutation-console.txt) |
| The same for the scripts in Redis that count requests and money | 32 | good | 225 | `d7fb84e` | [mutation-lua.txt](mutation-lua.txt) |
