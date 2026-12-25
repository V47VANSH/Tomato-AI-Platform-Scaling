# 0050. Guardrails are groups of checks, and policies say when they run

- **Version:** 1
- **Status:** Accepted

## Context

Until now a team could choose three things: whether personal data is hidden or refused, which topics are blocked, and whether an answer in the wrong form is repaired. That is too little for a company. Nobody could say "no key of ours may ever appear in an answer", or "the finance teams may not send database commands to a tool". And a rule for all 40 teams had to be set 40 times, where each team could take it back.

## Decision

**A group** is a list of checks with a name, such as `no-secrets`. It belongs to a team and can be shared through the usual access list ([0041](0041-one-way-to-give-access-v2.md)). There are ten kinds of checks: personal data, keys and passwords, own words and patterns, topics, attempts to change the instructions, database commands, program code, links, length, and required labels. Each says what happens when it finds something: refuse, hide it, or only note it.

**A policy** says when a group runs: at which places, for which requests, and for which it does not. The places are the question, the answer, what a model gives to a tool, what a tool gave back, and passages that a search found.

**The Platform team can make policies for all teams or for chosen ones.** The database allows nobody else to do that. Such a team sees the name of the policy, what it looks for and where. It does not see the exact words, and it cannot change it or switch it off.

**All policies that apply must be content.** There is no order and no "the first one decides", so no team can weaken a rule of the company with one of its own.

**A streamed answer is checked while it runs.** The gateway holds back each sentence until it is whole and checked. If a policy refuses, the stream ends with the error `guardrail_refused`, and the provider is stopped. Nothing is skipped because an answer is streamed.

**What always holds** needs no policy: personal data in a question is hidden or refused, and a trace never keeps a key that we recognise.

**A policy can only watch.** Then it writes into the trace what it would have done.

## Alternatives considered

- **Checks set directly in each team.** Simple, and it was our first form. The same list would be copied 40 times.
- **Policies with an order, where the first fitting one decides.** Usual in firewalls. One wrong place in the list switches off a rule, and nobody sees it.
- **Check a streamed answer at its end only.** Fast, but the caller has read the key by then.
- **Hold the whole streamed answer back.** Safe, and it takes away the reason for streaming.
- **Ask a model for every check.** It would find more attempts to change the instructions. It costs money and a second for each request. Such checks can be added to a group later.

## Consequences

- If a policy looks at answers, a stream moves sentence by sentence and no longer word by word. A text without an end of a sentence moves on after 600 bytes.
- A sentence that has left cannot be called back. If the third sentence is refused, the caller has read two.
- Rules find what has a known shape. A key of an unknown shape, or an attempt in clever words, passes. This lowers the risk and does not remove it.
- A team can be refused by a rule whose words it does not see. The error names the policy, so it knows whom to ask.
- Whoever loses access to a group keeps the policies that use it already. Otherwise taking something back would silently switch off a protection.
