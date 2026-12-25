# 0066. Data sets, and comparisons of prompts and models

- **Version:** 1
- **Status:** Accepted
- **Builds on:** [0065](0065-saved-prompts-v1.md), saved prompts, and [0041](0041-one-way-to-give-access-v2.md), one way to give access

## Context

A new text of a prompt can be better for the one question somebody tried and worse for all others. The same is true for a cheaper model. Without the same questions for both, the choice is a guess.

## Decision

**A data set has questions whose good answer is known.** A question has the values for the prompt, what the user writes, and the expected answer. It is never changed, only added or removed, so results stay comparable.

**A comparison asks every question with up to four versions of prompts and up to four models.** For each combination the console shows the accuracy, the usual time, the time within which 95 of 100 answers came, and the cost. Below, it shows the answers side by side, first those where one was better than another.

**An answer is scored in one of three ways:**

| Way | Score |
|---|---|
| The same text | 1 or 0. Spaces do not count |
| The same fields | The share of the expected fields that have the expected value. For answers in JSON |
| A model judges | 1, 0.5 or 0, with a reason. The judge does not learn which version or model has answered. Its cost is shown apart |

A request that failed counts as 0.

**The requests go through the gateway like all others**, in the name of whoever started the comparison. So a comparison reaches no model that this person may not use, all guardrails work, the costs are real, and each answer has a trace. The program that asks, the eval runner, gets a pass for this person from the control plane, and only while the comparison runs.

**Live requests go first.** At a gateway, comparisons get at most a quarter of the places. When these are taken, the gateway tells the eval runner to come back later. They also use only the first 80 percent of each limit. An answer never comes from the cache, because then its time and its cost would be wrong.

**Nothing is asked twice.** Each answer is stored at once. If the eval runner stops in the middle, another one goes on a minute later with the questions that are left.

## Alternatives considered

- **Ask the providers directly.** Quicker to build, but it needs their keys in a second place, and guardrails and limits would not count.
- **An application of its own for comparisons.** It would need access to everything that anybody compares. Then a person could reach a model through it that they may not use.
- **Run inside the control plane.** A comparison with 2,000 answers would share memory and connections with the console.
- **Use the cheap times at night.** Whoever writes a prompt wants to know now.

## Consequences

- A comparison costs the team's money and counts in its limits. If a limit is reached, the comparison ends and says why. The answers so far stay.
- A judge can be wrong. The reason beside each score lets a person check it.
- Limits: 500 questions in a data set, 2,000 answers in a comparison, three open comparisons for a team. Comparisons are kept for 90 days.
- Removing a question removes its answers from old comparisons, for all versions alike.
- Personal data in an answer is replaced before it is stored. Expected answers are kept as they were written, and everybody in the team can read them, so they should be invented.
