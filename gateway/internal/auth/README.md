# auth

Turns the header `Authorization` into a caller, or into the right refusal.

| File | Who comes |
|---|---|
| `key.go` | A program or a person with an API key. `Check` is the way in for everybody |
| `address.go` | From where a call comes, and whether the key works from there |
| `pass.go` | A person from the console, with a pass that the control plane signed five minutes ago at most |

| What is wrong | Answer |
|---|---|
| No key, or it does not look like one | 401, without asking anybody |
| The key does not exist, was revoked or has expired | 401 |
| We could not check it | **503**, never 401 ([why](../../../docs/decisions/0012-settings-refresh-v1.md)) |
| It was made for something else, or its owner lost the right | 403 |
| A pass: wrong, forged, of another kind, or older than five minutes | 401 |
| A pass of somebody who left the team | 403 |

**A pass can say that it is for a comparison** (`IsEvaluation`). Then live requests go first ([decision](../../../docs/decisions/0066-evaluations-v1.md)).

**A pass says who somebody is, and never what they may do.** The role comes from our settings at every request, so losing it counts within a second
([decision](../../../docs/decisions/0025-fast-access-checks-v1.md)). [`contracts/pass.v1.example.json`](../../../contracts/pass.v1.example.json) keeps both languages together.
