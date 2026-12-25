# sealed

Encrypts and opens what must not be read or changed outside our memory. One file, `sealed.go`.

| What | Where it lies | What it is bound to |
|---|---|---|
| Copies of the settings | In Redis and on our disk | |
| Keys of custom models | In the database, and in the settings | The address of the model |

It hides the content **and** proves that nobody has changed it. The second matters more: a copy says which keys work ([decision](../../../docs/decisions/0033-copies-of-the-settings-v1.md)).

**A model's key opens only together with its address.** Whoever can write to the database could otherwise change the address, and the gateway would send them the key.

**The encryption key can be replaced while everything runs.** Write both keys into `TOMATO_ENCRYPTION_KEY` with a comma between them, the new one first. The first one seals, and both can open.

A sealed copy is: `tomato-settings-1`, 12 random bytes, then the encrypted content. A sealed key is: 8 letters that name the encryption key, a dot, and the same in base64. The control plane makes both in
Python; tests here open values that it made.

`Fingerprint` makes the same letters out of the same text. Only we can make them, so nobody finds out the text by trying. Calls of tools that wait for a person are recognised by it.
