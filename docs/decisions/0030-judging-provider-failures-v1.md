# 0030. Judge a provider's failure by its meaning, not only by its status

- **Version:** 1
- **Status:** Accepted

## Context

After a failure the gateway must know whose fault it was. If the caller's, trying another provider is useless. If ours or the provider's, the caller should not notice.
We recorded what real providers send for a wrong key, an unknown model and a wrong request. The status alone misleads: Gemini answers a **wrong key** with 400 "bad request", and
OpenRouter does the same for an **unknown model**. By status, one expired key of ours would have blamed every caller.

## Decision

- **A 400 is also judged by its words.** The known phrases are listed in one place, each with the recording it comes from.
- **An error can arrive after status 200**, inside the stream. It is read there too.
- **A caller sees a provider's message only if the request itself was wrong.** Other messages can describe our account; OpenRouter's contain its id.
- **"Too many requests" is not a failure of the model.** It rests for as long as the provider asks, but for 5 minutes at most, because the advice can be wrong.
- **What took too long is not repeated with the same model.** The caller has waited enough, and it would probably be slow again.
- **When the caller leaves, nobody failed.** The breaker learns nothing from it.
- **A model's private thoughts are kept out of the answer** only where the provider marks them. The word `<thought>` alone may be what a team asked for.

## Alternatives considered

- **Go by the status only.** Shorter, and wrong for two of our three providers.
- **Try the next provider after every 400.** Never blames a caller wrongly, but every real mistake would be sent to, and paid for at, all providers.

## Consequences

- If a provider changes its words, its wrong key looks like the caller's mistake again. Recording the refusals anew shows it.
- A new provider needs its refusals recorded before it is used.
