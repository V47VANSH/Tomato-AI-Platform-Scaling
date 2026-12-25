# records

What a request leaves behind. The gateway writes these records, and the [ingester](../../README.md) brings them into the databases. Their exact form is in
[contracts/events](../../../contracts/README.md), and a test holds this code against it.

| File | Job |
|---|---|
| `usage.go` | What a request cost. The bill of a team is made of these, so none may be lost or counted twice |
| `trace.go` | What happened to a request. It explains and nothing depends on it, so it may be dropped |
| `alert.go` | Whose budget or limit an alert is about. The control plane reads these |
| `streams.go` | Where both wait in Redis |
