# 0071. Visitors look around with two shared accounts

- **Version:** 1
- **Status:** Accepted

## Context

Somebody who evaluates the platform should see the console from the inside. So far a platform admin has to create an account for each of them, and tell them a password. Many will not ask. But the console manages keys that cost money, and the sign-in page is open to the whole internet.

## Decision

**The sign-in page can have two buttons.** One opens an account that sees the whole platform and changes nothing. The other one opens an account that works in one team. They are there only if an installation names two accounts and their password in its settings. By itself it has none.

**A visitor is an ordinary person with ordinary rights.** There is no second way in and no special case in the checks of rights. An admin gives both accounts exactly the role that any stranger may have, and a budget cap to the team.

**The buttons are safe in the hands of a stranger:**

| Danger | What prevents it |
|---|---|
| Somebody reads the password in the page | The form says only which button was pressed. The server side of the console signs in. The control plane does not know the password either |
| Somebody asks for another account | There are two words that the form can say, and everything else is refused |
| A visitor changes the password, and the next one stands outside | The control plane refuses it for these accounts. Only a temporary password can be changed, and only the admin who made it knows that one |
| Pressing the button all the time uses up the sign-ins that the login service allows our address, and employees cannot sign in | At most 20 visitors a minute, counted before the login service is asked |
| A visitor reads the addresses of employees | Whoever only looks sees names. Emails are shown to those who manage people or applications, or who write rules that name a person. This holds for everybody, not only for visitors |

## Alternatives considered

- **Write an email and a password on the page.** Nothing to build. Everybody could change that password, and programs that search the internet for passwords would find it.
- **A console without signing in, only for reading.** Every address would need a second rule for people without an account, and one forgotten rule would open it to everybody.
- **A new account for each visitor.** Nobody would see what another one did. But anybody could create accounts without end, at a login service that counts them.

## Consequences

- Visitors see what other visitors have done. The page says so.
- The audit log says "visitor", and not which one.
- The limit of 20 a minute is counted in the memory of the console. With several copies of it, each one counts for itself.
- A person who only looks can no longer read a colleague's email in the list of the team. In the file with a team's settings, the owner of an application is then empty.
- Whoever knows the public key of the login service and copies the token of their own visit out of the browser could change the password there. An admin then sets it again.
