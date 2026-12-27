# 0071. Visitors try the platform with two shared accounts

- **Version:** 3
- **Status:** Accepted

## Context

Somebody who evaluates the platform should see the console from the inside. So far a platform admin has to create an account for each of them, and tell them a password. Many will not ask. But the console manages keys that cost money, and the sign-in page is open to the whole internet.

## Decision

**The sign-in page can have two buttons.** One opens an account in the Platform team, which sets caps, guardrails, routes and refund limits for all teams. The other one opens an account that works inside a team. Whoever changes something with the first can see what it does in the team. Beside them, the page leads to the support chat, which needs no account. The two buttons are there only if an installation names two accounts and their password in its settings. By itself it has none.

**Instead of the buttons, an installation can publish the two accounts with their password**, for example in a README. Our live one does. `TOMATO_TEST_LOGINS_URL` is the address of that page, and then the sign-in page and the support chat say where the logins are. The door to the support chat stays, because customers need no password.

**A visitor is an ordinary person with ordinary rights.** There is no second way in and no special case in the checks of rights. An admin makes a role with exactly what any stranger may do, and gives the teams budget caps. **Some rights belong in no such role:** managing people, roles and access, replacing or connecting provider accounts and tool servers, prices, and, in a team whose key a running program needs, managing keys.

**With a published password, everybody has what the buttons gave to everybody, and nothing more.** The password is made for this and used nowhere else, and still nobody can change it from the console. The emails stay in the settings of the control plane for that.

**The buttons are safe in the hands of a stranger:**

| Danger | What prevents it |
|---|---|
| Somebody reads the password in the page | The form says only which button was pressed. The server side of the console signs in. The control plane does not know the password either |
| Somebody asks for another account | There are two words that the form can say, and everything else is refused |
| A visitor changes the password, and the next one stands outside | The control plane refuses it for these accounts. Only a temporary password can be changed, and only the admin who made it knows that one |
| Pressing the button all the time uses up the sign-ins that the login service allows our address, and employees cannot sign in | At most 20 visitors a minute, counted before the login service is asked |
| A visitor reads the addresses of employees | Emails are shown only to those who manage people or applications. Everybody else sees names, and a rule can name a person by them. This holds for everybody, not only for visitors |

## Alternatives considered

- **Only looking, for the account that sees everything.** That was version 1 of this record. Nothing could go wrong, but nobody could try what the Platform team is for: change a limit, and see the next answer change.
- **Write an email and a password on the page.** Programs that search the internet for passwords find those of a page sooner than those of a README, so the page only says where they are.
- **A console without signing in, only for reading.** Every address would need a second rule for people without an account, and one forgotten rule would open it to everybody.
- **A new account for each visitor.** Nobody would see what another one did. But anybody could create accounts without end, at a login service that counts them.

## Consequences

- Visitors see what other visitors have done. The page says so.
- **A visitor can leave a team in a bad state for the next one.** Whoever runs such an installation needs a program that puts the settings back. The page can say so with `TOMATO_VISITOR_NOTE`. The programs of evaluators can get a route of their own with `TOMATO_EVAL_ROUTE`, so a visitor who changes the shared one does not disturb them.
- With a published password the limit of 20 visitors a minute does not count, only that of the login service for our address. Somebody who tries wrong passwords all the time could keep others out for some minutes.
- The audit log says "visitor", and not which one.
- The limit of 20 a minute is counted in the memory of the console. With several copies of it, each one counts for itself.
- Without the right to manage people or applications, nobody can read a colleague's email in the list of the team. In the file with a team's settings, the owner of an application is then empty.
- Whoever knows the public key of the login service and copies the token of their own visit out of the browser could change the password there. An admin then sets it again.
