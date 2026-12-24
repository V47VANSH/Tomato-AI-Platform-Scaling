# 0040. Common topics bring their related words, and meaning stays off

- **Version:** 1
- **Status:** Accepted. Completes [0037](0037-how-blocked-topics-are-found-v1.md): its first step gets more words, and its second step is not built

## Context

0037 finds the words of a topic, and wanted to recognise its meaning with a small model if a measurement allows it. We measured with 152 invented questions ([how, and all numbers](../../tests/topics/README.md)). From the name of a topic alone, the best setting of the models found 60%
of the questions about it, but blocked 3% of ordinary customer questions and 15% of those that only sound similar. A team would switch that off on the first day.

The name alone is too little as well: with "politics" blocked, "who will win the election?" went through.

## Decision

1. The gateway knows 13 topics that many teams block, among them politics, religion, medical, legal and investment advice, gambling, weapons and alcohol. Each has a list of related words, in English and some in Hindi. If a team blocks one of the topic's names, its words count too.
2. A word is only in a list if a customer of a food company hardly uses it for something else. "Party", "share" and "court" are missing for this reason: a party platter, a shared card, a food court.
3. Any other topic is found by its own words, as before. A team can add further words as topics of their own.
4. Meaning stays off.

This finds 65% of all questions about a topic, 63% of those with which the models were checked, and blocks none of the 70 harmless ones.

## Alternatives considered

- **The model with a stricter limit.** Blocks fewer harmless questions, but then finds a third or less.
- **Example questions for each topic, compared by the model.** Would probably work better. The fixed contract for topics has only names, so a request that comes through it could not use them.
- **A large model decides.** Understands the most. It adds 120 ms or more, and one more company sees every question.
- **Lists in the database, edited in the console.** Better for a company with many own topics. It can follow; the search stays the same.

## Consequences

- A third of the questions about a topic still get through. This is a guardrail against the usual cases, and not a guarantee.
- We wrote both the questions and the lists, so the 65% is optimistic. The comparison with the models uses the same questions.
- "A wine vinegar dressing" is refused if alcohol is blocked. We accept this, because the team asked for it.
- A new word needs a new version of the gateway.
- No model, no further service, and under a millisecond for a message.
