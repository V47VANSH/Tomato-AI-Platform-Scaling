# routing

Decides which models can answer a request, and in what order they are asked. Only rules: no network, and no look at the clock.

| File, in reading order | Job |
|---|---|
| `candidate.go` | What we know about a model, and which models can serve a request at all |
| `strategy.go` | The five orders: cheapest, fastest, best quality, by weight, as the team wrote them. Slow models to the end, and one model to the front |
| `speeds.go` | Remembers how fast each model lately was, for "fastest" and for "slow models to the end" |

The first model of the order gets the request. The others are the fallback, so every strategy returns all of them.

A new strategy is a new type with a method `Order` and one line in `strategies`. Its name must also be allowed in the table `routes`.
