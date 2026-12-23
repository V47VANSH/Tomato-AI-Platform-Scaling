# overload

Says no, at once, when there is more work than the gateway can do.

| File | Job |
|---|---|
| `limit.go` | One amount for all: places for requests, bytes for their bodies |
| `shares.go` | The same number of places for each team, or for each model |

Who gets a no, and what they are told, is decided where the limits are used: `internal/api` for all requests and teams, `internal/pipeline` for models.
