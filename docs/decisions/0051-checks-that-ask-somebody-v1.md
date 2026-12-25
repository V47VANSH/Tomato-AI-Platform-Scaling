# 0051. A check can ask a moderation model or the company's own program

- **Version:** 1
- **Status:** Accepted

## Context

The checks of [0050](0050-guardrail-groups-and-policies-v1.md) look for known shapes. They cannot say whether a text is a threat, and they do not know the company's own rules, such as "no discount above 20 percent". Moderation models know the first, and a program of the company can know the second.

Such a check sends the text of a team to somebody else. So it can also be used to carry texts out of the company.

## Decision

**Two more kinds of checks.** "Harmful content" asks a moderation model. "Own check" asks a web service of the company, which gets `{"policy", "place", "text"}` and answers `{"allowed": true}` or `false`.

**Both ask something that is in our list of models already**: a moderation model, or a web service as in [0049](0049-web-services-v1.md). So a second person has approved the address, its key is encrypted, its data level counts, and its price is known. A check cannot name an address of its own.

**They see the text without personal data**, and only after all other checks were content.

**All of them run at the same time, for five seconds at most.** Each check says what happens if there is no answer in time, or none that we understand: refuse the text, or let it pass and write that down. Refusing is the usual setting. A model that keeps failing rests for a while, like every other model, so callers do not wait five seconds each time.

**The caller's budget pays**, with a bill of its own for each check. It does not count as one more request of the key.

**An answer that is checked this way is made whole first** and streamed afterwards. Nobody can be asked after every sentence.

**A new group can be tried** on the newest 500 requests of the team, and a policy can only watch at first. Whoever may read the text of a request can mark a finding as a false alarm. The page shows for each policy how often it found something, and how often that was wrong.

## Alternatives considered

- **An address and a key in the check itself.** Fewer steps for the user. One person could then send every question of a team to any address in the world, and nobody would have to agree.
- **Ask while the answer is already streaming, and stop it later.** Faster, but the caller has read the harmful part.
- **Let everything pass when a check fails.** Usual elsewhere. A protection that switches itself off without a word is worse than none, so somebody has to choose it.

## Consequences

- With such a check on answers, the caller waits for the whole answer before the first word comes.
- Each check adds the time of its model to every request, often 200 to 500 ms.
- Trying a group does not ask models or web services, because 500 questions would cost money. "Only watch" is the way to try those.
- Keys and personal data are not in the past texts any more. Their signs, such as `[SECRET]`, are counted instead.
