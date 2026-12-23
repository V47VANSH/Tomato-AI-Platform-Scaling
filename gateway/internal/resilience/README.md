# resilience

Keeps answers coming while a provider fails. Only rules: no network, and no look at the clock.

| File, in reading order | Job |
|---|---|
| `reaction.go` | What to do after each kind of failure, as one table |
| `breaker.go` | The circuit breaker of one model |
| `breakers.go` | All breakers by name |

## The breaker in one picture

```
            5 failures in a row,
            or half of the last 20 calls within 30 s
  closed ----------------------------------------------> open
    ^                                                    |  ^
    | 3 trials worked                  the wait is over  |  | a trial failed:
    |                                                    v  | wait twice as long, up to 5 minutes
    +------------------------------------------------ half open
```

`Enter` gives a visit, or nil when the model must be left alone. Every visit ends with `Finish`. A visit that began before the last change of state
is ignored: an answer can take a minute, and its news is then old.

`OpenFor` opens it from outside: another gateway has found out that the model is broken. The longer of two periods counts.

A model that says "too many requests" is healthy, so it does not count as a failure. It rests for as long as the provider asks, at most 5 minutes.
