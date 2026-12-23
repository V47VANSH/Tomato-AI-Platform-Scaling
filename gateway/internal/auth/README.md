# auth

`key.go` turns the header `Authorization` into a caller, or into the right refusal.

| What is wrong | Answer |
|---|---|
| No key, or it does not look like one | 401, without asking anybody |
| The key does not exist, was revoked or has expired | 401 |
| We could not check it | **503**, never 401 ([why](../../../docs/decisions/0012-settings-refresh-v1.md)) |
| It was made for something else, or its owner lost the right | 403 |
