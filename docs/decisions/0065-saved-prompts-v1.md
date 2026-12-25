# 0065. Saved prompts, and a second person before production

- **Version:** 1
- **Status:** Accepted
- **Builds on:** [0041](0041-one-way-to-give-access-v2.md), one way to give access

## Context

What a model is told decides about its answers as much as the model does. Inside a program, a better text needs a new version of the program, nobody else can read it, and nobody can go back to yesterday's text at once.

## Decision

**A prompt is a thing like a model or a tool.** It belongs to one team, and the same page says who may use it. Programs name it: `tomato.prompt.name`.

**A version never changes, and a label points to a version.** Programs that name neither get the label `production`. So a release changes the next request, and going back is a release too.

**Moving `production` needs a second person.** One person with the right to release asks and says why, and somebody else of the same team approves it. The database refuses it too if nobody approved. A team's admin can switch this off for the team. All other labels, such as `staging`, need only the right to write prompts.

**The gateway puts the text together.** All gateways have the 20 newest versions and every version with a label in memory, so a prompt costs no question to a database. The prompt's messages come first, then those of the program.

**A release must not break a program:**

- A value that a version does not know is ignored.
- A variable can have a usual value. A variable without one has to be said, or the request is refused with the name of the variable.
- Before a release, the console names the variables that the version in production does not have.

**Values stay values.** The text is filled in once. A value that contains `{{another}}` stays as it is, so a customer cannot reach other values by typing braces.

**A version can also say the model, the temperature, the longest answer and the JSON schema of the answer.** They count only where the program says nothing.

**Each trace has the id of the version** that was used.

## Alternatives considered

- **Programs fetch the text and fill it in themselves.** Then every program needs our library, keeps old texts for a while, and we do not know which version gave an answer.
- **Name a version in the program.** Possible, and good for tests. For everyday use each better text would again need a new program.
- **A template language with conditions and loops.** It would be a small program that nobody tests, and that runs in the gateway.

## Consequences

- For up to a second after a release, some gateways still use the old version.
- A version older than the newest 20 and without a label is refused by the gateways. It can still be read and released.
- Other teams that may use a prompt see its name, what it is for and the number of its version, but not its text.
- Agents have versions of their own, and making one live still needs only one person.
