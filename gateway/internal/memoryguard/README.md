# memoryguard

Ends a test that uses more than 500 MB, so that a mistake in our code cannot fill the memory of a computer. Only tests import it, and no program does.

| File | Job |
|---|---|
| `guard.go` | Looks at the memory 50 times a second, from before the first test |
