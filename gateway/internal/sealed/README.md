# sealed

Encrypts and opens the copies of the settings that lie in Redis and on disk. One file, `sealed.go`.

It hides the content **and** proves that nobody has changed it. The second matters more: a copy says which keys work ([decision](../../../docs/decisions/0033-copies-of-the-settings-v1.md)).

A sealed copy is: `tomato-settings-1`, 12 random bytes, then the encrypted content. The control plane makes the same in Python; one test here opens a value that it made.
