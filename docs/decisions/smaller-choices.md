# Smaller choices

Every choice we made while building that is too small for a [decision record](README.md), with its reason. A row is added together with the code. When a choice is reversed, its row stays and names what
replaced it.

A decision record has alternatives and costs. Here one line is enough. If a row grows, or changes the design, it becomes a record.

## Provider answers

| Choice | Why | Where |
|---|---|---|
| Fields we do not know pass through unharmed, also when a stream is put together | Google's `thought_signature` must come back in the next turn, or an agent fails | `internal/chat`, `internal/providers` |
| An error never repeats the caller's text | Errors are logged, and the text may be personal | `internal/chat/errors.go` |
| Besides an error's status we also read its words | Gemini calls our wrong key the caller's bad request (400). One expired key would have blamed every caller, and nobody else would have been asked | [0030](0030-judging-provider-failures-v1.md) |
| A provider's message is shown only for the caller's own mistake | OpenRouter's messages contain the id of our account | `internal/providers/refusal.go` |
| Only `[DONE]` proves that a stream is complete | While recording, a stream with status 200 broke off after some words | `internal/providers/stream.go` |
| A finished stream is read a few bytes past `[DONE]` | Go keeps a connection only if it was read to its real end. 50 callers opened 158 connections in four rounds, now 50 | `internal/providers/stream.go` |
| A tool call in the answer sets the reason for the end to `tool_calls` | Gemini says `stop`, and an agent would not run the tool | `internal/providers/differences.go` |
| Thoughts are cut out of the text only with Google's own mark beside them | The word `<thought>` alone may be what a team asked for | `internal/providers/differences.go` |
| A tool call of another model gets a fixed note for Gemini | Gemini refuses a conversation in which its own note is missing, and a route may change the model in the middle of a run. Google names this note for exactly that case | `internal/providers/google.go` |
| The note is only added for Google's own address | Another provider could refuse a field that it does not know | `internal/providers/google.go` |
| `Provider` has one method, `Stream` | A second one would be a second set of failures to handle | [0029](0029-whole-answers-from-streams-v1.md) |
| 512 free connections to a provider, 256 before | As many as a gateway accepts. Under overload 2,509 and 2,217 answers a second against 1,320 | [measured](../../tests/load/runs/README.md) |

## Failures and routing

| Choice | Why | Where |
|---|---|---|
| Our services keep an idle connection for 150 seconds, longer than any caller | Python's server hung up after 5 seconds. A question that was already on its way was lost, measured with a pause of 5.5 seconds. The proxy keeps connections for 2 minutes, the gateways for 90 seconds | `tomato_common/web.py`, `internal/startup/gateway.go` |
| Results from an earlier round of the breaker are ignored | An answer takes up to a minute, and old news would end a trial | `internal/resilience/breaker.go` |
| "Too many requests" is no failure. The model rests for as long as it asks, but at most 5 minutes | The model is healthy, and its advice can be wrong | `internal/resilience` |
| A timeout of the whole answer is not tried again with the same model | The caller has already waited a minute | `internal/resilience/reaction.go` |
| A caller who hangs up teaches the breaker nothing | We ended it, so the provider did nothing wrong | `internal/resilience/reaction.go` |
| No new attempt later than 30 seconds after the request | Bounds the wait at 90 seconds, and the time a gateway needs to stop | [0029](0029-whole-answers-from-streams-v1.md) |
| A failure by the chaos header goes to the next model at once, and counts only for the key that sent it | Asking again proves nothing. A test must not take a provider away from other teams | `internal/pipeline` |
| "Weighted" uses the name of the session, not chance | A conversation stays with one model on every gateway, with nothing stored | `internal/routing/strategy.go` |
| The draw for it uses SHA-256 | Our own mixing of bits could neither be read nor judged by a test | `internal/routing/strategy.go` |
| An unmeasured quality comes last | One slow answer is cheap, bad answers are not | `internal/routing/strategy.go` |
| ~~An unmeasured speed comes first.~~ Replaced: one request in twenty tries it, the others ask it last | In the first real trial somebody met a slow model every few minutes, and 500 streams would all have gone to it at once | `internal/routing/strategy.go` |
| A measured speed is forgotten after 5 minutes | A slow model gets no requests, so nobody would see it recover | `internal/routing/speeds.go` |
| Our estimate of a request's length only orders the models. It never refuses | An estimate can be wrong, and the provider knows better | `internal/pipeline/estimate.go` |
| A model counts as slow only after three answers | One bad moment would send everybody to the second choice for five minutes | `internal/routing/speeds.go` |
| A model that was cut off for being slow is noted with the time that we waited, but only if that is more than we knew | Otherwise only its good answers would count. And a route with a short limit must not make it look fast for the others | `internal/routing/speeds.go` |
| Whoever wants a new try after "too many requests" cannot have it. The next model is asked | The model rests for all gateways as long as its provider asks for, and our tries would make that longer | `internal/resilience/reaction.go` |
| What is reserved from the budget counts with the first model's own `max_tokens` | It is what this model will be told | `internal/pipeline/bill.go` |
| A route remembers a conversation under the hash of its name | Callers can write anything into the name, also a phone number | `internal/shared/conversations.go` |
| A request without a level finds no model at all | It cannot happen, because every key gets one. If it does, our own code is wrong, and nothing leaves | `internal/config/data_levels.go` |
| Labels have only plain letters, and at most ten are allowed | They are words to sort by. With free text somebody would put content into them | `internal/api/labels.go` |
| In the form, rules are typed as lines such as `region = south, west` | Rows of small fields for each header, setting and condition would make a form of thirty fields | `portal`, `words/route-rules.ts` |

## The gateway at its edge

| Choice | Why | Where |
|---|---|---|
| A full gateway says no at once, and has no waiting line | A line turns too much work into timeouts for everyone | [0035](0035-a-gateway-accepts-what-stays-fast-v1.md) |
| ~~1,000 requests per gateway, 400 per team and model~~ Replaced by 500, 300 and 400 | The first numbers were guesses until the load tests measured them | [0035](0035-a-gateway-accepts-what-stays-fast-v1.md) |
| Whatever is remembered between requests has a fixed size or is forgotten when unused, and a test sends 10,000 requests of five kinds to prove it | A gateway runs for months. 100 bytes left by each request would be 1 GB after ten million | `tests/gateway/memory_test.go` |
| ~~The limit of 500 stays for now, although 500 short streams on one gateway now wait up to 106 ms, and not under 50 as before~~ Replaced by the next row | Limits, guardrails and records came after it was chosen, and cost a fifth more CPU. Behind the proxy, 500 callers wait 45 ms. Long answers are a different load, so they are measured before the first deployment, and the limit is set again with that result | [measured](../../tests/load/runs/README.md) |
| The limit of 500 stays for now | On Linux, which the servers have too, 500 short streams on one gateway wait 12 ms. The 106 ms before were measured under Windows. Long answers are still a different load, and are measured before the first deployment | [measured](../../tests/load/README.md#the-gateway) |
| All request bodies together may take 256 MB | 1,000 requests of 10 MB would need 10 GB, and a gateway has 1 | `internal/startup/settings.go` |
| An unknown address gets 404 with the code `invalid_request` | The fixed contract has no code of its own for it | `internal/api` |
| An unknown key gets 503 while the control plane is away, not 401 | People would search for a mistake they did not make | `internal/auth` |
| Keys are stored as a plain SHA-256, without the slow methods for passwords | A password can be guessed, so guessing must be slow. Nobody can guess 32 random bytes | `internal/auth` |
| A person's own key needs the permission to have one at every request, not only when it is made | Whoever loses the right must not keep its result | `internal/auth` |
| A gateway gets 105 seconds to stop | Docker cuts after 10 by itself, and an answer may take 90 | `compose.yaml` |
| The caller's address is the last entry of `X-Forwarded-For`, and only behind our own proxy | Only our proxy writes the last entry. The rest can be invented | `internal/api/test_hooks.go` |

## Guardrails

| Choice | Why | Where |
|---|---|---|
| Slow patterns run only where a text has eight digits in one row | All patterns on all text took 4.3 ms for 10 KB, now 0.2 ms | `internal/guardrails/search.go` |
| Our own small table for unusual digits and spaces, not the library `x/text` | It has no way back to the original text, and we must replace exactly what was written | `internal/guardrails/plain.go` |
| The same value gets the same placeholder. Another way to write it gets another one | The caller must get back exactly what they wrote | `internal/guardrails/placeholders.go` |
| A number in the arguments of a tool call becomes a text | `[PHONE_1]` without quotes is no JSON, and the provider would refuse the request | `internal/guardrails/request.go` |
| Pictures, speech and Google's `thought_signature` are not searched | Changing one letter destroys them | `internal/guardrails/request.go` |
| The first twelve digits of a card number are hidden as Aadhaar | An exception for cards would have let "1234 5678 9012 2024" through | `internal/guardrails/aadhaar.go` |
| Three years in a row stay, unless the check digit or a word speaks for Aadhaar | A model cannot compare years that it does not see | `internal/guardrails/aadhaar.go` |
| New library: `santhosh-tekuri/jsonschema` | Go has none. It knows all versions of JSON schema and uses Go's own patterns, which cannot be made slow | `internal/guardrails/format.go` |
| A check of an answer stops after 100,000 steps | 1,300 bytes of schema took one second, and each further level doubled it. One request could have kept a processor busy for days | `internal/guardrails/work_limit.go` |
| A schema has at most 100,000 bytes, and its patterns 20,000 parts together | 300 patterns such as `a{1,1000}` fit into 8 KB, and took 280 MB of memory. The parts are counted before the pattern is built | `internal/guardrails/pattern_limit.go` |
| Schemas and answers have at most 100 levels | The library keeps the way to each problem. An answer with 9,000 levels took 2.2 seconds and 2.2 GB in passing | `internal/guardrails/work_limit.go` |
| Only as many schema checks at once as there are processor cores | It is pure calculation: more at once would not be ready earlier, and only need more memory | `internal/guardrails/work_limit.go` |
| A schema may not refer to other documents | The gateway would open files, or addresses in our network, for a caller | `internal/guardrails/format.go` |
| `json_object` is checked too, as "any object" | A caller who asks for JSON and gets a sentence has the same problem | `internal/guardrails/format.go` |
| A caller who writes `[PHONE_1]` themselves gets their own phone number there | It is their own data, and avoiding it would cost a third search | `internal/guardrails/placeholders.go` |

## Settings that reach the gateway

| Choice | Why | Where |
|---|---|---|
| One version for all settings, changed by triggers in the database at the very end of a transaction | No code can forget it. At the end, changes wait for each other only for a moment | [0031](0031-one-settings-version-v1.md) |
| Settings are read in one transaction that sees a single moment | Otherwise a key could arrive without its team | `repositories/snapshot.py` |
| Settings with a mistake are refused as a whole | Leaving out only the wrong part would hide it | [0031](0031-one-settings-version-v1.md) |
| A team without a default route is left out, with its keys and routes | Half a team would make gateways refuse everybody's settings | `repositories/snapshot.py` |
| A team that has set no guardrails gets hidden personal data and one repair. No budget means no limit | The safe side for personal data. For money, only a person can say what is too much | `repositories/snapshot.py` |
| Settings without a mode for personal data are refused, also an old copy | Guessing could let a phone number out | `internal/config/prepare.go` |
| The database accepts only texts as blocked topics | A gateway refuses unreadable settings whole, so one team's mistake would keep new settings from everybody | `sql_0005` |
| The snapshot already carries the ids of models and prices, which only accounting needs | Otherwise the contract would change right after it is made | `contracts/` |
| The control plane looks twice a second whether something changed, and tells the gateways. The code that makes a change does not | One forgotten place would leave a revoked key working for ten more seconds | [0033](0033-copies-of-the-settings-v1.md) |
| The whole copy of the settings is encrypted and protected against changes, not only the credentials in it | Whoever could change the copy could give themselves a key | [0033](0033-copies-of-the-settings-v1.md) |
| A message about a broken model holds a duration, counts for at most 5 minutes, and is not passed on | Clocks differ, and two gateways could keep a model closed for ever | [0033](0033-copies-of-the-settings-v1.md) |
| The Redis client must be told to follow our time limits (`ContextTimeoutEnabled`) | It ignores them by default. A start without Redis took 6 seconds instead of 4 | `internal/shared` |
| New libraries: `go-redis`, `redis`, `cryptography`, and `miniredis` for tests only | Go has encryption but no Redis, Python has neither. `miniredis` can be switched off inside a test | [0033](0033-copies-of-the-settings-v1.md) |

## Control plane and database

| Choice | Why | Where |
|---|---|---|
| Two ports, one of them never published | Internal addresses cannot be reached by mistake | [0028](0028-test-hooks-v1.md) |
| Each internal address says which service may use it, and each service has its own token | A list in some other place would be forgotten | `api/service_access.py` |
| `/health` does not ask the database, `/ready` does | Restarting a service repairs no database | `api/` |
| Migrations are plain SQL files | Row rules have no Python form, and reviewers read SQL | `database/migrations` |
| The Platform team has its own copies of the four roles | "Platform permissions exist only there" becomes a fact of the table | `database/migrations` |
| Passwords reach Postgres already scrambled | The server cannot write them to its log | `database/` |
| Audit entries: a counter as id, one writer at a time for each team, the time hashed in UTC | A chain needs an exact order, and must be checkable from anywhere | `database/migrations` |
| The first models, prices and routes are a file. What exists already is never changed by it | A change by an admin must survive the next release | `catalog/` |
| Free models carry the price of the paid version | With a price of zero, budgets and cost reports would show nothing | `catalog/real.toml` |
| The exchange rate stands beside each price | An old cost can still be explained later | `catalog/real.toml` |
| The shared default route asks the fastest model, a second one the cheapest | Our cheapest models are the slowest or have the smallest free limit | `catalog/real.toml` |
| New keys have the role Viewer, and only the use "models" | The fewest rights that work | `services/teams.py` |
| A command creates teams and keys until the console exists | Otherwise no real team could use the gateway yet | `operate.py` |
| Log lines are cleaned by name, by value and by shape, and so is Python's own report of a failed log call | Two leaks were found by a test that searches everything written, not only our own lines | `packages/common` |
| Metrics use the pattern of an address, never the real one | Otherwise every team becomes a new series | `packages/common` |
| If two people change the same thing at the same moment, the slower one hears so, for every change in one place | Our code asks whether a name is free, and a moment later it is not. The database refuses it rightly, and "internal error" would send somebody looking for a mistake | `api/problems.py` |
| A field in the wrong form is refused in words, and without the pattern | `^[^@\s]+@…` does not help somebody who has mistyped an email address | `api/problems.py` |
| A text with the letter number 0 is refused where the database's answer comes back, and not in every form | It is the only letter that Postgres cannot store. The next form would forget the check, and answer "internal error" | `api/problems.py` |
| Postgres accepts 200 connections, twice its default | Our services together may open 131. The complete load test was turned away once at 100, and 74 were open with 50 people in the console and one gateway. Smaller pools would make people wait although the database still has time | `compose.yaml`, checked by `scripts/check_databases.py` |

## Rights

| Choice | Why | Where |
|---|---|---|
| The database itself refuses to lose a team's last admin | Two admins who remove each other at the same moment each still see the other one. Only a lock in the database notices it | `sql_0007` |
| Who has a disabled account is no admin | They cannot sign in, so nobody could manage the team | `sql_0007` |
| A team without an admin, made by an operator or a test hook, can be changed freely | The rule is that a team cannot lose its last one, not that it must have one | `sql_0007` |
| "Nobody gives away a right they do not have" also holds for giving a role to a person or a key | Otherwise somebody who may only manage members could make themselves an admin | `domain/access.py` |
| A revoked key stays revoked, a person makes keys only for themselves, and the default roles stay: the database keeps these three too | One forgotten condition in our code would be enough to break them | `sql_0007` |
| A team finds a person of another team by the exact email address, and learns only an id | It has to add colleagues without being able to list them | `sql_0007` |
| A test takes back every migration alone, not only all of them together | After a bad release only the newest one goes back | `test_migrations.py` |

## Access lists

| Choice | Why | Where |
|---|---|---|
| Triggers keep the list of things, not the services | A new way to make a model or a route cannot forget it | `migrations/versions/sql_0015/1_things.sql` |
| An approved provider account and a route of the Platform team are given to everyone at once, by a trigger | So it was before there were access lists. Whoever wants it otherwise takes that grant back | `sql_0015/2_grants.sql` |
| Which things a team knows, what is opened for it, and what one caller may use are three functions, one built on the other | Each fits on a page. A page about what exists must not need the rule about who may use it | `sql_0015/3_the_rule.sql` |
| A team can ask these functions only about itself | They see all teams. A mistake in one page must not be able to show another team's list | `sql_0015/3_the_rule.sql` |
| What a team decided for a thing itself counts more than what it decided for its box | One model of an account can then be open to all while the rest is kept for some | `sql_0015/3_the_rule.sql` |
| Giving the same access again changes only its end | Two grants that differ in their end date would raise the question which one counts | `services/access.py` |
| A decision about access is recorded in the team that decides | Its people look for it there. The team that asked sees the answer on its request | `services/change_requests.py` |
| Another team's route shows its name and its owner, not its models | Whoever may use the door needs to know nothing about the room | `repositories/routes.py` |
| The settings hold once what everyone may use, and for each caller only what differs | 100 teams with 2,500 people and 400 models: 1 MB in 0.6 s. With full lists it was 10.7 MB in 3.5 s | `repositories/access_for_gateways.py` |
| Callers with the same list share it, by a number | Most people of a team may use the same things | `repositories/access_for_gateways.py` |
| A model wins over a route of the same name, and what belongs to the team over what others gave it | A name must mean one thing, and nobody else can change what a team's own name means | `repositories/access_for_gateways.py` |
| A team of tests knows the test models and routes of the Platform team, but not what another team of tests has made | Every team of the test hook is such a team, and whoever uses one must not see what another one builds | `database/migrations/versions/sql_0018` |

## Login

| Choice | Why | Where |
|---|---|---|
| PyJWT checks the tokens, and only two kinds of signature are allowed | A signature is nothing to write oneself. With "any kind", a caller could choose one without a signature | `domain/login_token.py` |
| The public keys of the login service are kept for ten minutes and read again at most every ten seconds | A withdrawn key must end here too. A token that names an invented key must not make us ask each time | `services/login.py` |
| "Cannot be checked right now" is 503 and never 401 | A 401 sends people to the login page, which would send them back | `services/login.py` |
| The role of a person is never read from the token, but from our database at every request | A token lives an hour. A lost role must count at the next click | `api/person_access.py` |
| Each address of the console names the permission it needs. One without stops the start | A forgotten check opens an address to everybody, and nobody would notice | `api/person_access.py` |
| One request is one transaction, saved before the answer leaves | A "done" that was not saved is worse than an error | `api/person_access.py` |
| A team that is not yours gives 404, the same as one that does not exist | Otherwise ids could be tried out | `api/person_access.py` |
| The platform's people look into a team with an empty list of rights, and only where an address allows it | To run the platform gives no right to change a team | `api/person_access.py` |
| An admin tells a new colleague a temporary password. No mail is sent | Supabase's own mail sends a few messages an hour, and its links would need a public address of the console | `services/accounts.py` |
| Until it is changed, a temporary password opens only the page that changes it | The admin knows it as well | `api/person_access.py` |
| An ended session is remembered by its own number, not by its token | The token is replaced every hour, and a stolen copy could be of an earlier one. Every token of a session names it | `sql_0013`, `repositories/people.py` |
| Rows of ended sessions are swept away whenever somebody signs out | They have nothing left to do after an hour, and a job of its own would be one more thing to watch | `repositories/people.py` |
| After a new password, tokens made before it are compared to the second | A token knows its own time only to the second. Somebody who signs in again at once must not be refused | `repositories/people.py` |
| Nobody replaces the password of somebody who may do more on the platform | Whoever sets a password can sign in with it | `services/accounts.py` |
| The first admin gets in only while the Platform team has none, and only if public sign-up is off | Otherwise a stranger could make an account with that address and own everything | `services/accounts.py` |
| `httpx2` asks the login service | FastAPI's own tests use it, so it adds no library | `clients/login_service.py` |
| A pretend login service, started only by its own settings file | Tests need no network and no account, and whoever clones the repository can try the console. Its password is public, so it is not part of the settings for test hooks, which a real deployment may use | `services/mock_login`, `tests/pretend-login.env` |
| The mistakes planted in the door are written by hand | Each needs a test with a real database, so a tool that tries hundreds would take an hour | `tests/mutation/console_faults.py` |

## The pass for the playground

| Choice | Why | Where |
|---|---|---|
| A signed token of a kind of our own (`tomato-pass+jwt`), and only one kind of signature | Nobody can use a login token as a pass, or let a pass say how it wants to be checked | `domain/passes.py`, `internal/auth/pass.go` |
| Gateways get the public halves of the signing keys with their settings | Nothing has to be given to a gateway by hand, and no gateway can make a pass | `services/gateway_settings.py` |
| The settings have a new version when the signing keys change | The database does not know these keys, so gateways would not notice | `services/gateway_settings.py` |
| Whoever may have a key of their own may use the playground, with the same 60 requests a minute | It is the same thing without a key: a person tries something, and the team pays | `api/passes.py` |
| The people of the platform get no pass for a team that they are not in | Whoever plays, spends the money of that team | `api/passes.py` |
| A new pass leaves no entry in the audit log | It changes nothing, and each request with it has a trace that names the person | `api/passes.py` |
| Requests with a pass are counted for the person in this team | Without a key there is nothing else to count by | `Key.CountsAs` in `internal/config` |

## Settings of a team in the console

| Choice | Why | Where |
|---|---|---|
| The name of an application never changes | Costs, traces and reports are found by it. A second name for the past would split every sum | `sql_0014` |
| A key carries the name of its application as well as its id, and a foreign key makes both the same | Gateways and reports work with the name. Without the rule, a mistake could write costs to the wrong application | `sql_0014` |
| An application is switched off, never deleted | Its keys and its history must stay explainable | `services/applications.py` |
| Whoever leaves the team no longer answers for its applications, and the console says "nobody" | A name that nobody can reach would look as if all were well | `repositories/applications.py` |
| The terminal and the test hook make the application by themselves, the console asks for it | There somebody types one line. In the console, one sees who answers for it before a key exists | `services/applications.py` |
| Nobody changes or removes a person or a role that may do more than they do | Otherwise somebody who only manages members could remove the admins | `domain/access.py` |
| Whoever manages keys can revoke any key of the team, also one with a bigger role than their own | A leaked key has to be stopped by whoever hears of it first, and stopping it gives nobody more rights | `services/keys.py` |
| A person finds colleagues to add only by the exact email address | A team does not learn who works in other teams | `services/members.py` |
| A role that a key has or had cannot be deleted, only emptied | The key's history names it | `services/roles.py` |
| In the Platform team, the shared default roles are not offered | They look the same there, and could do nothing for the platform | `repositories/roles.py` |
| A person's own key allows 60 requests a minute, 90 days at most, and only models | It is for trying things out. An application gets a key of its own with the limit it needs | `api/keys.py` |
| The Platform team can set a first cap or a lower one alone. For a bigger one somebody asks and somebody else approves, also if a platform admin wants it | One stolen or careless account must not be able to spend without limit | `services/platform_teams.py` |
| When a cap is lowered, a budget above it comes down with it | "The cap cannot be lowered because the budget is higher" would leave the platform waiting for the team | `repositories/policies.py` |
| A budget with a cap cannot be removed. The database refuses it too | The cap is in the same row | `sql_0009` |
| A route cannot have the name of a model | A caller names either in the same field, and could not say which one they mean | `services/routes.py` |
| The shared route "default" can be changed, but not removed or renamed | Every team that has chosen none uses it | `services/routes.py` |
| Real teams do not see the models and routes of the mock provider | The gateway would refuse them anyway, so a team would only wonder why | `repositories/routes.py` |
| A new price begins at once and leaves the old one | Old costs can still be explained | `services/provider_accounts.py` |
| Everything the platform does to a team stands in that team's audit log, and an admin from the platform is shown at the top of the team's pages for 30 days | It cannot be prevented ([0015](0015-roles-and-permissions-v2.md)), so the team has to learn of it | `services/platform_teams.py`, `api/teams.py` |
| No answer of the console's API may be stored by a program in between | Each depends on who is asking, and one of them holds a new key | `apps.py` |

## Requests that need a second person, and the audit log

| Choice | Why | Where |
|---|---|---|
| A request remembers the cap of that day. If it changes meanwhile, an approval is refused | Nobody should approve a different step from the one they read | `services/change_requests.py` |
| Only one request for the same cap can wait | Otherwise nobody could say which of two was approved | `sql_0010` |
| The database compares the kind of a request with the kind inside its proposal | The row rules look at the first, our code carries out the second. A team must not ask for one thing and mean another | `sql_0012` |
| Approving, the new cap and both entries in the audit log are one transaction | An approval without its effect, or an effect without its name, is worse than an error | `services/change_requests.py` |
| A refusal needs a reason, an approval does not | The team has to know what to do next | `services/change_requests.py` |
| Each kind of request has its own address for the decision | Each needs another right, and the rule stands in the first line of an address | `api/change_requests.py` |
| Every member of a team can read its audit log | It holds no secret, and whatever is done to a team should not be one inside the team | `api/audit_log.py` |
| A name that the team cannot see is left empty, also in the log | The log must not become the way to learn who works elsewhere. The Platform team sees the name | `repositories/audit_log.py` |
| A chain is worked out again when somebody asks, not every hour | 300,000 entries take about three seconds | `repositories/audit_log.py` |
| Each hour, what we saw the last time must still be there | A chain cannot show that its own end is missing. Test teams are left out, because there can be thousands | `services/audit_watch.py` |

## Provider accounts

| Choice | Why | Where |
|---|---|---|
| The Platform team can try its own account at once. All others get it after a second person has agreed | Nobody can judge a server that has never answered | `sql_0016`, `repositories/snapshot.py` |
| Neither the person who prepared it nor the one who asked may decide. The database refuses it too | Two names on the paper must be two people | `services/provider_accounts.py`, `sql_0016` |
| Once approved, its address and its models cannot become something else. A trigger in the database refuses it too | Otherwise the approval would hold for a server that nobody has looked at | `keep_what_was_approved` in `sql_0016` |
| A model that is added later waits for its own approval, and the account goes on meanwhile | Nobody should have to choose between a new model and the ones in use | `sql_0016`, `repositories/provider_accounts.py` |
| An approval covers everything that waits at that moment, and shows each model with its price | One decision for ten models, and the paper says exactly what was decided | `domain/change_requests.py` |
| Accounts are switched off and never deleted, and never renamed | Traces, costs and routes name them | `api/provider_accounts.py` |
| The address, the prices and the key pages of 20 providers are a file, and not a table | It is only for the start of an account. What was chosen from it is stored with the account | `catalog/known.toml` |
| Its prices are in dollars, and become rupees with the rate of the installation when a model is added. The rate is stored with the price | Providers write dollars. An old price can still be explained | `domain/known_providers.py` |
| The gateway checks the address again each time it connects, after the name was looked up | A name can point to our own network a second after somebody approved it | `internal/providers/addresses.go` |
| Every address that is not on the public internet is refused, also cloud metadata, and whatever a later standard adds | A list of the bad ones would always be one too short | `contracts/custom-model-addresses.json` |
| No redirects and no proxy for an account from the console | Each would lead around the check | `internal/providers/connection.go` |
| Its key and its extra headers are encrypted together with its address. With a new address, both have to be entered again | Whoever can write to the database could otherwise change the address, and receive our key | `domain/sealing.py`, `internal/sealed` |
| The names of extra headers are stored in the open, their values are not | The approver must see what is sent. A value can be a key | `sql_0016` |
| If a key cannot be opened, only this account is switched off | One wrong key must not keep new settings from everybody | `internal/config/credentials.go` |
| `TOMATO_ENCRYPTION_KEY` can hold two keys | One can be replaced while everything runs | `internal/sealed`, `domain/sealing.py` |
| Its name must not be that of another account or of a team, also not of one that the person cannot see | Callers write it in front of a model. Two of the same name would send requests to the wrong bill | `is_account_name_taken` in `sql_0016` |
| Everybody in a team can read the list of known providers | It is public knowledge, and the pages of an account need the names in it | `api/provider_accounts.py` |
| Without a choice, an application counts between public and internal when somebody changes its level | Its callers may say "public" themselves, so setting "public" takes a protection away, and setting "internal" adds one | `services/applications.py` |

## Anthropic's format

| Choice | Why | Where |
|---|---|---|
| Headers that begin with `anthropic-` go on to the provider, whatever they are called. Only the one that names a workspace stays here | New abilities come with new headers. A workspace decides who pays, and that is ours to say | `internal/api/messages.go` |
| The key may stand in `x-api-key`, but only at addresses of this format | Programs for this format put it there. At the old addresses nothing changes | `internal/api/exchange.go` |
| Claude Code's name for a session counts as ours, if the caller sends none of our own | A conversation then stays with one model without any setting | `internal/api/chat.go` |
| A provider that cannot count tokens answers 404 and not with a guess | The program then makes its own estimate, and knows that it is one | `internal/pipeline/count.go` |
| Counting costs nothing and leaves no trace. Guardrails and access lists hold all the same | The text leaves the house too | `internal/pipeline/count.go` |
| If a policy asks a model or service outside about each question, nothing is counted (404) | That check has a price, and counting has no bill. Sending the text without the check would go around the policy | `internal/pipeline/count.go` |
| Without a limit from the caller, an answer may have 16,000 tokens | The format demands a number, and thinking counts too | `internal/anthropic/question_out.go` |
| `temperature` and `top_p` are left out without an error | Nearly every program for OpenAI's format sends them, the newest models refuse them, and one route can have models of both kinds | `internal/anthropic/question_out.go` |
| All instructions of the system come first, also those from the middle of a conversation | Older models refuse them in the middle | `internal/anthropic/question_out.go` |
| "Any JSON object" becomes a sentence in the instructions | The format only knows schemas. We check the answer anyway | `internal/anthropic/question_out.go` |
| Claude Code's line for Anthropic's billing is taken out for other providers | Anthropic takes it out itself. Another model would read it as an instruction | `internal/anthropic/question_in.go` |
| Without a price for the provider's cache, its tokens cost the same as the rest of the question | Nobody has to know these prices to add a model, and a missing one is never too cheap for reading | `internal/config/prepare.go` |
| Counts of the cache that cannot be true are ignored: less than nothing, or more than the question | They would make a request cheaper than it is, or give money back | `internal/chat/answer.go` |
| If writing into the cache is dearer than reading, the reservation expects that for the whole question | Otherwise the real cost could be a quarter higher than what was reserved for the question | `internal/pipeline/bill.go` |
| `top_n` of a reranking is not sent on. We cut off the answer ourselves | One provider calls it `top_k` and refuses the other name | `internal/tasks/question.go` |
| An answer with fewer embeddings than texts counts as broken, and the next provider is asked | The caller would give the numbers of one text to another | `internal/tasks/answer.go` |
| The pretend embeddings count words | Texts with the same words are then similar, so a test can check a search | `internal/mockprovider/task.go` |
| The end of a text that a guardrail held back is sent before the text is closed, and not at the end of the answer | In this format every text has an end of its own, and nothing may follow it | `internal/guardrails/restored_stream.go` |
| "Your credit is used up" counts as our mistake, although the provider says "bad request" | The caller cannot help it, and another model can answer | `internal/providers/refusal.go` |
| A code is recognised by its field, its letters and at least 64 of them | The field "data" can also hold the text of a document, with a phone number in it | `internal/guardrails/request.go` |

## Reports in the console

| Choice | Why | Where |
|---|---|---|
| A second summary of the traces, by hour | A month of 40 busy teams is 5 million rows by minute. Adding them up took 40 seconds, from the hours it takes 0.2 | `telemetry/sql_0002` |
| The rows by minute are kept for a week | They only show the last hour. A year of them would need more disk than the traces | `telemetry/sql_0002` |
| The counts of waiting times are added up with 27 plain sums, and not with our own aggregate | 28 ms against 655 ms for a month. An aggregate in SQL calls a function for each row | `repositories/reports.py` |
| Fixed times to choose from: the last hour, day, week, month | Each has the right step for its chart, and nobody can ask for ten years at once | `domain/reports.py` |
| Hours and days begin where those of the budgets do, in India | Otherwise "today" on two pages would be two different days | `domain/reports.py` |
| If the database with the traces is away, the Overview still shows money and tokens, and says what is missing | They come from the ledger, in the other database | `services/reports.py` |
| A search is stopped after five seconds | A few wide searches could otherwise keep that database busy while new traces wait | `services/reports.py` |
| The list for the platform takes the newest of each team, and then the newest of these | The index knows a team and a time. An index by time alone would cost disk and time at every request | `repositories/traces.py` |
| Test teams are in a report only if somebody asks for them | A load test would hide everything else | `api/reports.py` |
| Reading a text is written into the audit log before it is shown, and the platform's people cannot read any | The text can still contain what a pattern does not find, such as a name | `services/reports.py` |

## Test hooks

| Choice | Why | Where |
|---|---|---|
| A setting chooses what test teams ask: real models, or the mock provider | Evaluators must meet real models; in CI there are no keys | `TOMATO_EVAL_ROUTE` |
| A test team without wishes gets 600 requests a minute and ₹100 | A low default would refuse a load test of 50 streams | `settings.py` |
| Uses of the hook are counted in the audit log | It holds every use anyway. A second counter could disagree with it | `services/eval_teams.py` |
| With IPv6, a whole /64 network counts as one caller | Everybody has one, and could use a new address each time | `domain/eval_team.py` |
| Old test teams are disabled by the next use of the hook, 20 at a time | Needs no timer, and their keys have already ended | `services/eval_teams.py` |

## Limits and budgets

| Choice | Why | Where |
|---|---|---|
| Day, month and total are counted for every team, also without a budget | A budget for the month that is set on the 15th must know what was spent since the 1st | `limits/counters.go` |
| A day ends at midnight in India | The teams and their budgets are there | `limits/counters.go` |
| An empty budget is told before a full minute | "Come back in three seconds" would be wrong if the budget is empty | `limits/admit.lua` |
| A request counts for the day on which it began | Its reservation is there, and the ledger uses the same time | `limits/limits.go` |
| The last 60 seconds count, not the minute of the clock | Around the end of a minute, twice as many could come | `limits/admit.lua` |
| The time is that of Redis | The clocks of two gateways are never exactly the same | `limits/admit.lua` |
| Both scripts can be repeated: the reservation shows that a request was admitted, and a sign that lasts an hour shows that it was settled | The Redis client repeats a command by itself after a broken connection. Otherwise it would reserve or pay twice | `limits/admit.lua`, `limits/settle.lua` |
| What a crashed gateway reserved is given back by the next request of the team, and not by a job | No extra program that can fail. Without a next request, nobody misses the money | `limits/admit.lua` |
| Redis gets 100 ms to answer | It usually needs about one. A caller should not wait for a broken one | `limits/limits.go` |
| Mistakes in the Redis scripts are written by hand for the mutation test | The tool for Go does not read Lua | `tests/mutation/lua_faults.py` |
| The check of a policy costs money, but does not count as a request | Somebody with a limit of ten requests has asked ten questions, and does not know how many checks the company runs | `pipeline/outside_checks.go` |
| Limits for a minute are left out of the ledger | They are over before the record arrives there | `limits/limits.go` |
| A changed amount begins its alerts again, and a limit of 0 has none | 75% of the new amount is news. "0 of 0 used" is not | `limits/settle.lua` |
| Alerts wait in Redis until the database has them, and 10,000 at most | They are not lost when the control plane restarts, and cannot fill Redis when it stays away | `limits/settle.lua`, `services/alerts.py` |
| A message to Slack has only the field `text`, one to an own program also the numbers | Nothing then depends on what Slack does with fields that it does not describe | `services/alerts.py` |
| A message goes to the address that was checked, not to the name again | A name can lead to the public internet for the check and into our network a moment later | `clients/channels.py` |
| "Used now" shows the amount that is used up first | A limit can have three amounts, and only the nearest one will stop somebody | `words/limits.ts` |
| The bar turns yellow at 75%, where the first alert comes | Two different borders would only confuse | `components/meter.tsx` |

## The cache

| Choice | Why | Where |
|---|---|---|
| A field of a request that we do not know means: not from the cache | It could change the answer, and nobody would notice | `cache/question.go` |
| Texts with more than 60 words or with a line break must be the very same | The judge has learned from single sentences | `cache/cache.go` |
| How long a request waits for it can be chosen | 100 ms are enough for the judge on our computers. On a slow one it was always too late, so that only the same words were found | `GATEWAY_LONGEST_CACHE_SEARCH` |
| Only answers that end by themselves, with at most 16 KB, are kept | Half an answer would be given to everybody | `pipeline/cached.go` |
| Only answers of a model that would be asked now | A team may have lost the right to a model, or sends more sensitive data today | `pipeline/cached.go` |
| The budget is checked before the cache | "Used up" should mean the same for everybody, and not depend on what somebody asked before | `pipeline/pipeline.go` |
| A route whose settings do not say whether it is personal counts as personal | An older control plane does not send it, and the careful answer costs only a request | `config/prepare.go` |
| The gateways have their own user in the database, which can only use the answers | It is the only thing that they read there | `sql_0034/2_row_rules.sql` |
| The cache can only be switched for a whole team | Whether answers are personal is a matter of the route, and there it can be said | `api/cache.py` |

## The bill of a request

| Choice | Why | Where |
|---|---|---|
| What was used is settled after the last byte has left | The caller does not wait for our accounting | `internal/api/chat.go` |
| A provider that sends no token count, or breaks off, is counted by us: four bytes are one token, rounded up. The record says that it is an estimate | Zero would be a gift for whoever hangs up before the end, where the count stands | `internal/pipeline/meter.go` |
| A provider's count below zero, or above ten million tokens, is not believed. Ours takes its place | With the first, a broken or dishonest server would give a team its budget back. With the second it would use it up | `internal/pipeline/meter.go` |
| A price is at most ₹100,000 for a million tokens | Price times tokens has to fit into 64 bits. A slip of a few zeros in a form would otherwise come out below zero | `api/forms.py` |
| The caller's `usage` shows the same numbers as the ledger, also when we counted | Otherwise no team could check its bill | `internal/pipeline/meter.go` |
| A failed attempt that the caller has seen nothing of costs the team nothing | They did not get it. The few tokens are ours to pay | `internal/pipeline/pipeline.go` |
| A repair is paid by the team, and `usage` contains it | Two calls were really made, and a team can switch repairs off | `internal/pipeline/repair.go` |
| The reservation is the price of the first model, with 500 tokens for the answer if the caller sets no limit | The first one answers nearly always. If another does, the difference is settled | `internal/pipeline/bill.go` |
| The journal gets its line before the provider is asked | If we crash in between, the ledger still learns of the request | `internal/pipeline/bill.go` |
| Every answer carries the two headers with the limit, not only a refusal | A program can slow down before it is refused | `internal/api/chat.go` |

## Guardrails inside a request

| Choice | Why | Where |
|---|---|---|
| Topics are looked for in the original text, after personal data was hidden in a copy. Both come before the limits | A refused request should cost nothing, and gets a trace too. That trace must not have personal data | `internal/pipeline/inspect.go` |
| An answer is repaired once, by the model that gave it | It knows its own words, and another model has its own mistakes. A second repair rarely helps and doubles the wait | `internal/pipeline/repair.go` |
| The model is told what was wrong with placeholders in place of values, also with values that it made up itself | A repair is one more message that leaves the house | `internal/pipeline/repair.go` |
| A stream with a JSON schema is sent when it is whole | It can only be checked then, and words that have left cannot be repaired | `internal/pipeline/replayed_stream.go` |
| An answer that calls a tool is not held against the schema | The schema describes the final answer | `internal/pipeline/repair.go` |
| The refusal of personal data names the kinds and never the values | The message is logged and shown on screens | `internal/pipeline/inspect.go` |
| Policies read the question as the caller wrote it, and only afterwards personal data is hidden | A check for personal data would otherwise find only our own placeholders | `pipeline/policies.go` |
| An answer is checked before the caller's personal data comes back into it | A policy is about what the model says. The number that the caller sent themselves is no finding | `pipeline/policies.go` |
| Keys, own words and personal data are looked for in all messages. The other checks look only at what users write | A program's own instructions contain commands and links on purpose | `guardrails/check.go` |
| What a model gives to a tool is checked when it is whole, each text for itself, and once more as it was written | Half an argument cannot be read. A key can be hidden in a name instead of a value | `guardrails/watched_text.go` |
| A private key that has begun is held back to its end, at most 8 KB | Its lines look harmless one by one | `guardrails/watched_text.go` |
| An error says which policy refused, and never what it found | The error may be written into a log, and then the key would be there | `pipeline/policies.go` |
| Traces never keep a key that we recognise, also when no policy looks for keys | Many more people may read traces than may see keys | `pipeline/transcript.go` |
| A pattern that Go cannot read breaks only its own check. The console refuses it before | One wrong sign in one team would otherwise stop new settings for the whole company | `config/policies.go` |
| Patterns may not look ahead or behind | Go cannot do it, and for that every text is searched in a time that grows only with its length | `domain/checks.py` |
| A check that cannot hide a part refuses, if it was told to hide | "Hide" asks for protection. Letting the text pass would be the opposite | `config/policies.go` |
| A refused stream counts as a success of the provider, and is charged | The provider worked. If refusals counted as failures, one policy could switch a healthy model off | `pipeline/policies.go` |
| The checks to try come with the request, and not the name of a group | Somebody can try a group before any policy uses it, and the gateway keeps nothing | `api/try_checks.go` |
| Who takes past texts to try checks stands in the audit log, once for all of them | Taking 500 texts is reading 500 texts | `services/findings.py` |
| Findings are added up by hour when a trace is saved | Counting them in the traces of a month would take seconds each time somebody opens the page | `telemetry/sql_0004` |
| A false alarm can only be marked where the policy did find something, and by who may read the text | Otherwise the numbers would say nothing, and nobody can judge a text that they have not read | `services/findings.py` |
| The time of such a check counts as waiting for others | Our own added time would otherwise look 300 ms longer, and nobody would find the reason | `pipeline/outside_checks.go` |

## When Redis is away

| Choice | Why | Where |
|---|---|---|
| The rate limit during an outage is divided by a number from the settings (`GATEWAY_COPIES`) | The gateways count themselves only through Redis, which is away | `internal/limits/outage.go` |
| Whether Redis is back is asked by writing something | A Redis whose memory is full still answers a "ping", but takes nothing. The outage would end and begin every second | `internal/limits/limits.go` |
| It is asked once a second, by one task and not by requests | Otherwise every request would wait 100 ms to learn the same | `internal/limits/keeper.go` |
| 100 connections to Redis for each gateway | The library takes 10 for each core. With 2 cores, 500 streams queued for these 20: half of them waited 56 ms longer, and only 5 to 8 ms with 50. More than 50 changed nothing. 100 leaves room, for about 6 MB of memory | [measured](../../tests/load/runs/README.md), `internal/shared/shared.go` |
| One late answer is no outage. A request asks up to five times, for 100 ms each, and only if nobody got an answer meanwhile, the gateway counts alone. A clear error is an outage at once | The load test showed it: a busy gateway got the answers of a healthy Redis too late, counted alone, and refused 11,000 good requests. Asking again is safe, because the script reserves once | `internal/limits/keeper.go` |
| A request that was unlucky five times, while others got answers, is let through | It is our fault and very rare. What it used is counted afterwards | `internal/limits/keeper.go` |
| Usage that Redis takes too late waits a second, and nobody asks again for it | The caller has the answer already, and should not wait for our accounting | `internal/limits/keeper.go` |
| The usage is settled before a stream is closed, and not in a task of its own | The caller has every word and `[DONE]` by then. A gateway that stops waits for open requests, so it waits for their usage too | `internal/api/chat.go` |
| 50 waiting records are handed in at once, and only those that failed wait again | One by one was slower than a busy gateway adds new ones. The outage did not end before the load did, and after 15 minutes the gateway would have refused everybody | `internal/limits/keeper.go` |
| Usage waits in memory for Redis, 20,000 records at most. All of it is in the journal too | About 10 MB. Without a border, a long outage would use up the memory | `internal/limits/keeper.go` |
| The outage ends only when Redis has taken everything that waited | Before that, budgets there would be too low | `internal/limits/keeper.go` |
| All test teams together may spend ₹1,000 a day, which can be changed | Anybody can make such a team while the hooks are on, so the sum must have a border | `internal/startup/settings.go` |

## The journal

| Choice | Why | Where |
|---|---|---|
| It is written five times a second, and each time forced onto the disk | A caller never waits for it. If the computer stops, a fifth of a second is missing | `internal/journal/journal.go` |
| One line of JSON for each event, and new files every five minutes | A crash damages the last line at most. Old files can be deleted while we go on | `internal/journal/journal.go` |
| If the disk fails, lines wait in memory up to 8 MB. After that they are lost, counted and reported | Without a border, a full disk would also use up the memory | `internal/journal/journal.go` |
| After a failure, all waiting lines go into a new file | Half a line may be in the old one. A line that is there twice does no harm, because the ledger takes a request only once | `internal/journal/journal.go` |
| The gateway does not start without a folder for it | Better to learn this at the start than with the first money | `internal/journal/journal.go` |

## Traces

| Choice | Why | Where |
|---|---|---|
| A trace is made after the last byte | Only then is it known how a stream ended, and nobody waits for it | `internal/api/chat.go` |
| Requests without a valid key, or with a body we cannot read, have no trace | They belong to no team, or have nothing to show. The log has them | `internal/api/chat.go` |
| Question and answer are cut after 16 KB each. Of a question the last messages stay | One team with long documents would fill the database. The last message says what the caller wanted | `internal/pipeline/transcript.go` |
| Where an answer was cut, the last word and digits before it go too | Half a phone number is not recognised as one | `internal/pipeline/transcript.go` |
| The answer is searched for personal data once more, and so are the names of session and model | A model can make up a number, and a caller can write one anywhere | `internal/pipeline/trace.go` |
| A stream that broke off keeps status 200 and has an error code. If the caller left, it has status 499 | The caller did get 200. A caller who leaves is not our failure, and 499 is the usual number for it | `internal/api/trace.go` |
| A failed attempt that the caller left has an outcome of its own, `caller_left` | Counted as a provider's failure, it would blame somebody for nothing | `contracts/events` |
| Traces go to Redis five times a second, all together | A message for each request would double the work of Redis | `internal/telemetry/queue.go` |
| A trace that Redis does not take is dropped, and not tried again | Otherwise they pile up in our memory exactly when something is broken | `internal/telemetry/queue.go` |

## The ingester

| Choice | Why | Where |
|---|---|---|
| `pgx` talks to Postgres | Go's standard library has no driver for it. This one is the most used, and needs nothing else | `go.mod` |
| 500 usage records or 100 traces in one transaction | A trace has up to 35 KB, so 100 are a few MB at most | `internal/ingester/run.go` |
| It waits 200 ms between two deliveries that are not full | Otherwise every single request would be a transaction. Nobody looks at a dashboard five times a second | `internal/ingester/mover.go` |
| A record that Postgres refuses for its content is put aside; after any other error all are tried again | "The value is impossible" stays true for ever. "The database is away" does not | `internal/ingester/database.go` |
| A delivery that has begun is finished before the ingester stops | Otherwise its records would wait a minute until another one takes them over | `internal/ingester/mover.go` |
| Which record of 500 is wrong is found by storing them one by one | It happens hardly ever, and then the simplest way is good enough | `internal/ingester/mover.go` |
| The letter with the number 0 becomes `�` in a trace | JSON allows it and Postgres refuses it. A caller could make all their traces disappear with it | `internal/records/trace.go` |
| It waits at most 5 seconds for a table that somebody else holds | The records are safe in Redis. A waiting transaction would hold up others in turn | `internal/ingester/database.go` |
| The gateways' token for the journal is not the one for the control plane | Otherwise the ingester would know a token that can create teams | `.env.example` |
| Records from the journal go to the ledger and not into the counters | They come five minutes late and are nearly always doubles. Only the ledger can tell | `internal/journal/handover.go` |

## Reports

| Choice | Why | Where |
|---|---|---|
| Money comes from the ledger, waiting times and errors from the traces | Traces may be dropped. A bill made of them would be too low | `services/usage_report.py` |
| A report never reads single requests, only the two summaries | A month is as quick as a day | `repositories/usage_report.py` |
| Its days are those of India | So are the budgets, and the two must agree | `domain/usage_report.py` |
| So far it is a command and not an address | Nobody could call the address yet. The console gets it, with its check of who may see which team | `control_plane/operate.py` |
| The control plane is ready without the database of the traces | Keys, budgets and settings do not need it | `database/connection.py` |

## Tests and tools

| Choice | Why | Where |
|---|---|---|
| Charts are drawn by a program from kept runs, as SVG and without a library | Nobody can type in a number that no run has. The files are small, sharp at any size, and show their changes in Git | `scripts/draw_charts.py` |
| The scale of "what breaks first" grows by ten at each step | The parts reach from 0.002 to 2,200 times the launch. On an even scale all but two would lie on zero | `docs/charts/what-breaks-first.svg` |
| In the test cluster a gateway asks for half a core | One computer must be able to make enough work for eight copies, and still run the load tool | `infra/kubernetes/local/smaller.yaml` |
| The wave has five teams | One team alone may only have 300 answers in progress at each gateway, and would be refused before any gateway is busy | `tests/kubernetes/run.py` |
| Copies in the test leave after 30 seconds, and after 3 minutes in a real cluster | A test cannot wait for minutes. The way they leave is the same | `infra/kubernetes/local/smaller.yaml` |
| The memory test uses four connections to Redis, and puts a new pretend Redis in place of the old one before it measures | Each connection has 64 KB of buffers, and the pretend one keeps the name of every key it ever had. Both looked like a leak of ours, and could have hidden one | `tests/gateway/memory_test.go` |
| Tests of an exact moment, such as "after one hour", use a clock that stands still (`synctest`) | The clock of Windows moves in larger steps than that of Linux. Two planted mistakes were noticed on one and not on the other | `keeper_test.go`, `queue_test.go` |
| The tests of the guardrails end themselves at 500 MB, and this guard is a package of its own | Go starts imported packages first. One planted mistake filled 6 GB in seconds while the lists of words were prepared, before any test had begun | `gateway/internal/memoryguard` |
| ~~It compares the smaller of the last two rounds with the second one.~~ Replaced by the next row but one | One buffer more or less is no leak. A leak makes every later round bigger | `tests/gateway/memory_test.go` |
| It looks ten times in the two seconds after each round, and the smallest number counts | On a busy computer something may still be finishing. That once looked like a leak of 114 KB, and over 15 rounds there was none | `tests/gateway/memory_test.go` |
| It compares the time after 2,000 requests with the time after 8,000 more, and measures again for a minute before it calls anything a leak | On an overloaded computer Redis is late, and usage waits in the gateway for up to half a minute until it has been handed in. That looked like 60 bytes for each request. A leak never goes away by waiting. And it now finds 25 bytes instead of 50 | `tests/gateway/memory_test.go` |
| A mock provider, although real ones exist | Real ones do not fail on command, and their free quota is small | `internal/mockprovider` |
| The mock has an answer that lasts a minute | A test presses Stop and must find it talking. The usual nine words last 0.36 seconds, and a busy computer was slower than that | `internal/mockprovider` |
| The mock has its own copy of OpenAI's shapes | A shared mistake would be invisible | `internal/mockprovider` |
| The mock's list of requests has no upper limit | A list that forgets could "prove" something false | `internal/mockprovider/request_log.go` |
| The mock times every word from the arrival of the request | Small delays would add up, and a load test would blame the gateway | `internal/mockprovider/timing.go` |
| Contract tests switch off the silent retries of OpenAI's library | A second attempt would hide a failure | `tests/contract` |
| Tests are chosen by data flow and judged by mutation tests | Coverage says only that a line ran | [Testing](../../tests/README.md) |
| `startup/gateway.go` is left out of the mutation tests | It only connects parts. Tests with a whole gateway cover it, and are too slow to repeat for every break | `tests/mutation/run.py` |
| Go mutation tests use 16 workers together, not one for each core and copy | 64 used up the memory of a PC. Tests that could not start then counted as noticed breaks | `tests/mutation/run.py` |
| A mistake in Go that the tests beside it do not notice is tried again with the tests of the whole gateway | How the steps of a request work together is tested there. Without the second look, a mistake there looks like a gap although a test would notice it | `tests/mutation/whole_gateway.py` |
| The rules of the database have tests of their own, as the user of each service | The console looks first, so a test through the console passes also when the rule behind it is broken | `test_row_rules.py` |
| A leak in the gateway means that its memory grew in each of three rounds | The buffers of the Redis library fill up slowly and then stop growing. One round could not tell them from a leak | `gateway/tests/gateway/memory_test.go` |
| In the tests of the console's API, nobody may hear the sentence for the slower of two people, unless the test is about them | The database refuses what our own checks refuse, with the same status. So a test went on passing without the check, and with it went the sentence that says what to do | `tests/integration/database/console.py` |
| Two people at the same moment are one open transaction and one person who waits for it | Eight at once met only by luck, and on a busy computer they came one after the other. The test then proved nothing and passed | `test_platform_teams.py`, `test_console_routes.py` |
| Before anything is broken, the tests must pass on the whole code | A test that always failed once "noticed" every break, and the result looked perfect | `tests/mutation/run.py` |
| A test that lost its connection is repeated, and does not count as a noticed break | Two breaks in the database rules once counted as noticed, only because Windows had no free port left | `tests/mutation/run.py` |
| A planted mistake in a rule of the database is only noticed by a test that uses the rule | Tests that compare the text of all rules also fail for a text that a later migration has replaced. Eight mistakes in such texts looked noticed and broke nothing | `tests/mutation/run.py`, `sql_faults.py` |
| A quick test loads the data of the load tests into real databases | When a table changes, this data has to change with it. Otherwise only a load test of half an hour would show that | `test_load_data.py` |
| Mutation tests keep no compiled Python and read output as UTF-8 | On Windows some breaks were wrongly called "not noticed" | `tests/mutation/run.py` |
| Load tests do not count the first two seconds | All callers connect at the same instant there, as real ones never do | `tests/load/request.js` |
| The mock provider gets 4 cores in load tests | With 2 it is full before the gateway, and we would measure the mock | `tests/load/compose.yaml` |
| 50 streams run for a full minute, as a test of their own | It is the number we promise, so it should not depend on ten seconds | `tests/load/run.py` |
| The load test for long answers has a pretend answer of 20 seconds, and each caller asks once, within ten seconds of the others | The capacity plan expects 20 seconds. The answer of a minute is ended by the gateway itself. When all callers began in the same instant, the test measured that instant: 64 ms of delay with 50 callers, and 3 when they came one after the other | `tests/load/run.py`, `internal/mockprovider/answer.go` |
| No step with 4,000 callers any more | In run `afe2724` the mock itself was 259 ms late there (p95), so no test of a gateway may use more than 2,000. The load tool alone needed 1 GB for it, and a PC with little memory stopped every run | `tests/load/run.py` |
| Go tidies its memory as often as it does by itself (`GOGC` is not set) | Four times less often gave no more answers a second with 500 and 1,000 streams, and took twice the memory | `compose.yaml` |
| The mock forgets its requests before each load step | Every step starts from the same state. Before, the memory of one step contained the requests of all earlier ones | `tests/load/run.py` |
| Chaos tests stop real services while 20 callers keep asking | The table of outages in the operations document would otherwise be only a promise | `tests/chaos` |
| The privacy tests read the files of Postgres and Redis, and ask no database | Both also write a journal of every change. A phone number could be there although no table shows it | `tests/privacy` |
| `tests/test-hooks.env` is added on top of `.env` for tests | Nobody has to change their own settings, or remember to change them back | `tests/test-hooks.env` |
| CI names foreign actions by exact commit | A version can be moved to other code | `.github/workflows` |
| `.gitleaksignore` lists false alarms one by one, each with its reason | A rule for a whole folder could hide a real secret | `.gitleaksignore` |
| An image that two services use has one builder: `gateway-1` for the gateways, `prepare-database` for the control plane | When both built it at the same moment, Docker could stop with "already exists". That happened in 1 of 6 builds, and in none of 20 since | `compose.yaml` |
| Docker never looks for our own images on the internet (`pull_policy: never`) | They exist only where they were built. A new computer asked Docker Hub for `tomato/gateway` before building it, and whoever owns that name there could have sent it any program | `compose.yaml` |
| Complete output of the test runs is kept in the repository | Anybody can check what a claim rests on, also after CI has deleted its logs | [results](../../tests/results/README.md) |
| The pretend login service and a real Supabase project are asked the same eight questions, the real one only by hand | All other tests rest on the pretend one. A run on GitHub has no real project, and should not need one | `test_both_login_services.py` |
| Coverage of the Python services is measured with greenlets | SQLAlchemy asks the database in one. Without the setting, everything after the first question counted as never run, and well tested files showed 43% | `platform/pyproject.toml` |
| Each program that a Go mistake starts may use 2 GB | One mistake made an endless loop that took 3.5 GB, and the whole run was stopped with it. Now only that program stops, and the mistake counts as noticed | `tests/mutation/run.py` |
| Our own lists of planned mistakes are checked at every push: does each still find its text in the code? | A changed line made four of them useless for days, and only the next long run would have said so | `tests/mutation/run.py check` |
| `ARCHITECTURE.md` in the main folder says on one page what `docs/` says in full, and has no version | Whoever judges the project looks there first. It repeats little and links to the versioned documents, which stay the ones that count | `ARCHITECTURE.md` |

## The console

| Choice | Why | Where |
|---|---|---|
| Three calls to Supabase of our own, not its library | The library is made for browsers that hold the token themselves, and ours must never see it. Signing in, renewing and signing out are 60 lines | `portal/src/session` |
| Renewed a minute before the end, once for all parts of a page | A page asks for several things at once, and a session can be renewed only once | `renewal.ts` |
| If the login service is away, the old session is still tried | It may be good for another minute, and nobody is wrong | `proxy.ts` |
| The console asks again who somebody is at every page | A role that was taken away counts at the next click | `frame.ts` |
| The sign-in form works without scripts, all others need them | Without its script, a form would write the password into the address | `sign-in/form.tsx` |
| Only scripts with the number of this one answer run | A script that somebody smuggles into a page does nothing | `safety-headers.ts` |
| Styles in the page are allowed | Bars need their width. A style cannot load anything from elsewhere, because pictures and fonts have their own rule | `safety-headers.ts` |
| The description of the API is a file in `contracts/`, and a test compares it with the code | The console's client is made from it. A changed field breaks its build, and not a page that somebody is using | `describe_api.py` |
| No library for windows, menus and forms | The browser has them: `dialog`, `popover`, `select`. They work with a keyboard and a screen reader, and load nothing | `portal/src/components` |
| No link loads its page in advance. ESLint finds one that does | Every page would ask the control plane for ten others | `eslint.config.mjs` |
| TypeScript 5.9 and not 7 | The checks for likely mistakes and the maker of the client do not work with 7 yet | `portal/package.json` |
| Browser tests make their own people and teams, and remove them | They can run at the same time, and in the database that somebody works with. The teams stay as teams of a test, because their audit logs cannot be deleted | `portal/e2e/prepare.ts` |
| `npm run dev` listens on this computer only | By itself it is open to everybody in the same network | `portal/package.json` |
| Our own charts, 200 lines, and no library | Four charts of two kinds. Each can be read with a mouse, with the arrow keys and as a table, which few libraries offer | `components/charts/time-chart.tsx` |
| Colours of charts are checked by a program, for both backgrounds | Nobody can see with their own eyes what somebody with another colour vision sees | `globals.css` |
| p50, p95 and p99 are three steps of one colour | They are one thing in an order, not three things | `globals.css` |
| All times are India's | Days and months of the budgets begin there at midnight. Two people who talk about the same request see the same time | `words/times.ts` |
| Money that somebody types never becomes a fraction in the computer | 1073741824.10 would come out a tenth of a millionth wrong, and a budget must be what was typed | `words/numbers.ts` |
| A little is never shown as nothing: `<0.01%`, and nearly all never as all | One failed request in a million is not "0%" | `words/numbers.ts` |
| The messages of a request are loaded only when somebody asks for them | Reading them is written into the audit log. Whoever looks at the delay has not read them | `traces/[request]/conversation.tsx` |
| A search is written in the address | It can be sent to a colleague, and the Back button works | `traces/filters.tsx` |
| One menu for every team. The Platform team finds its part on the same pages | Somebody who looks for keys goes to the page with keys, whoever they are. No second console to learn | `app/teams/[team]` |
| A new key and a temporary password appear only in the window that made them | They are never part of an address, of the browser's history or of a page that is opened again | `components/dialog.tsx` |
| A button in a line says for a screen reader whom it is about: "Remove: Ravi" | Ten buttons called "Remove" cannot be told apart by ear | `components/dialog.tsx` |
| A refused form keeps what was typed | Nobody types an address twice because the role was wrong. By itself, React empties the form | `components/form.tsx` |
| The team's own pages say for 30 days that the Platform team gave it an admin | Nobody can prevent it, so at least nobody can miss it | `components/admins-from-the-platform.tsx` |
| While a request for a bigger cap waits, the budget shows it in place of the button | Nobody asks twice, and nobody wonders whether it was sent | `budgets/page.tsx` |
| Words for the audit log are made from the names that were stored. Only the odd ones are on a list | A new kind of entry can be read without a change of the console | `words/audit.ts` |
| A team reads "the Platform team" and no name | The database gives a team only the names of its own people. The Platform team sees the names in its own view | `words/audit.ts` |
| The chain of the audit log is checked when somebody asks for it | 300,000 entries take about three seconds. The control plane watches the newest entries by itself | `audit-log/page.tsx` |
| The connection test says so if another model answered | The gateway hides a failing model from callers, and here somebody wants to know exactly that. The reason comes from the trace | `models/test-connection.ts` |
| An account has a page of its own, and the list only shows its state | Ten models with prices, a key and an approval do not fit into a line | `providers/[account]/page.tsx` |
| First somebody chooses the provider, then the form knows its address, models and prices | Nobody has to look up what is the same for everybody | `providers/new/page.tsx` |
| The route of the test teams is shown without buttons | The form does not know the models of the mock provider, so saving would lose them | `routes/routes.tsx` |
| The playground asks the gateway through the console, and gets a new pass for every question | The pass never reaches the browser, and a role that was taken away counts at the next question. Making one takes about 7 ms | `gateway/ask.ts` |
| Only our own pages can ask there: the origin that the browser names must be ours | The browser would add the cookie also to what another website sends | `session/our-page.ts` |
| Time and cost under an answer come from its trace, a second later | It is what the budget was charged. A sum of our own could differ | `playground/answer-facts.tsx` |
| The code on the page is made without a library, and the tests run it | Three short texts. A quote or a line break in a message is where such code usually fails | `words/snippets.ts` |
| After signing in, the console asks "who am I?" once before it opens a page | The very first admin gets an account by this question. With the real login service that takes a third of a second, and whatever the page asked in that time was refused | `app/sign-in/actions.ts` |
| Both kinds of gateway show the same token to the control plane | They get the same settings, so a second secret would protect nothing | `.env.example` |
| The gateway for tools counts calls under the name of the key with "/tools" behind it | An agent uses several tools for one question. Together they would use up the requests per minute for models | `pipeline/tool.go` |
| Each call from outside gets a list of tools made for it | The library of the protocol then refuses everything else by itself. No other caller's tools are in memory there | `tools/door.go` |
| We tell callers what we know about a tool, and not what its server claims | Many programs ask their person before a call that destroys something. An unknown tool counts as one | `tools/door.go` |
| "x-mcp-header" is taken out of the arguments' schema | With it, a caller would send a value a second time, in a header, where no policy looks | `tools/look.go` |
| At most 8 MB of answers for one call, and one minute | A server without an end would fill the memory of everybody | `tools/outside.go` |
| "Try" calls the real tool, with a warning if it changes something | A pretended call would not show whether the key and the values are right | `tools/[server]/try-tool.tsx` |
| PyYAML reads OpenAPI documents | Half of them are written in YAML, and Python has no reader for it. Its safe form makes only texts, numbers and lists | `domain/openapi.py` |
| The list of known tool servers has only addresses that answered us | An address from a blog can be old or false, and people type their keys in there | `catalog/known_tool_servers.toml` |
| The setup text never has a key in it, only the place where the program finds one | People paste such files into Git | `words/tool-setup.ts` |
| A person's own key is made for tools too | It is the one that they put into Cursor or Claude Code. What they may use there, their role and the access lists say | `api/keys.py` |
| We read the pages of a sign-in place ourselves, and not with the library | The library refuses every address without https, also for a test on this computer | `internal/tools/signin_pages.go` |
| "https://a.example" and "https://a.example/" are the same server when it describes itself | One of the 15 known servers writes it differently from its own address | `internal/tools/signin.go` |
| Whoever was sent to another place comes back within ten minutes, once, and as the same person | Otherwise somebody could send a link around, and work with the account of whoever follows it | `repositories/tool_sign_ins.py` |
| A fingerprint of a call is made with our key, and is no plain hash | An amount or a telephone number has few possible values. Whoever reads the database could try them all | `internal/sealed/sealed.go` |
| Values are brought into one order before the fingerprint is made | A model writes the same call with other spaces the second time | `internal/pipeline/approvals.go` |
| "equal" does not look at capital letters, "other" does | Both then stop more and not less, if a tool takes "in" for "IN" | `internal/config/tool_rules.go` |
| An application is known by its name and environment in a fingerprint, and not by its key | A new key does not lose the approvals that wait | `internal/pipeline/approvals.go` |
| A refused call is remembered for an hour | A model would otherwise ask again at once, and people would click without reading | `repositories/tool_rules.py` |

## Knowledge

| Choice | Reason | Where |
|---|---|---|
| A passage has at most 1,200 letters, and never belongs to two headings | The small model reads about twice as much and no more. A passage about two things is similar to neither | `agent_runtime/knowledge/passages.py` |
| Its place, "Refund rules. Refunds > Cold food", is in front when the model reads it | "It is paid in full" says nothing alone | `agent_runtime/knowledge/indexer.py` |
| The two lists are joined by places, and not by points | Likeness of meaning and points for words are different scales. The place in a list means the same in both | `agent_runtime/knowledge/storage.py` |
| Word files are read by hand from their XML | It is forty lines. The usual library brings a parser in C with it, for writing files too | `agent_runtime/knowledge/reader.py` |
| Headings in Word are known by the name "heading 1" and not by the id of the style | A German Word calls the id "berschrift1", and the name stays English | `agent_runtime/knowledge/reader.py` |
| A version that is "being read" for ten minutes is begun again | The process that read it is gone, for example after a restart | `agent_runtime/knowledge/storage.py` |
| Documents are uploaded inside JSON, as base64 | It is a third larger, and every address of the console keeps one form with one check | `control_plane/api/knowledge.py` |
| The Platform team sees which bases a team has, and not what is in them | It needs the names to give access, and no document for that | `sql_0029/2_row_rules.sql` |
| "Today" is the day in India | A rule that ends on the 31st ends there at midnight | `sql_0029/1_tables.sql` |
| The files of the small model come with a checksum | Docker stops if somebody has changed them at the other side | `embedder/Dockerfile` |
| Levels are kept side by side for each conversation, and not only the highest | Two gateways can note at the same moment, and neither has to read first | `gateway/internal/shared/levels.go` |
| How sensitive the answers of a server are, its own team says, without a second person | They know what is behind it, and a wrong word harms only their own data | `control_plane/services/tool_servers.py` |
| The conversation itself says how far a run is: calls without a result are next | A second list of "what is open" could disagree with it | `agent_runtime/agents/engine.py` |
| A program asks for the answer of an agent again and again | An answer can take days if a person must allow something. No connection stays open that long | `agent_runtime/agents/api.py` |
| Skills are read with a tool, and only one line of each is in the instructions | Ten long texts in every question cost money, and most of them do not matter for it | `agent_runtime/agents/toolbox.py` |
| Notes about a person are kept without personal data, and shown to nobody else | An agent needs "eats no onions" and not a phone number | `agent_runtime/agents/engine.py` |
| A run counts as lost after two minutes without a sign | Its process says every few seconds that it is there. A model can take a minute | `agent_runtime/agents/storage.py` |
| After a break, the timetable does what it has missed once, and not once for each day | Ten mornings at once after a holiday help nobody | `agent_runtime/agents/worker.py` |
| The key for conversations is made from the token of the runtime | One secret less to keep. Both services know that token already | `tomato_common/conversations.py` |
| Who used what is added up by a trigger on the traces | The function that adds traces was copied with each new summary. A trigger sees exactly the new rows, and the function stays as it is | `telemetry/sql_0006/1_use_by_hour.sql` |
| In a table to download, a text that begins like a formula gets a ' in front | A program for tables works it out otherwise, and somebody could have written it into the name of an application | `control_plane/domain/numbers.py` |
| Access counts as unused after a month, and only what somebody got by name | A role or a team is a rule for many. That one of them does not use it says nothing | `control_plane/services/numbers.py` |
| An opinion is stored with the settings and not with the traces | It stays when the trace is deleted after 90 days, and people write only into one database | `sql_0032/1_what_is_kept.sql` |
| In the file of settings, teams that somebody chose are named by their ids | A team cannot see which other teams there are. Only the Platform team chooses teams | `control_plane/settings_file/document.py` |
| In the console, only a text that was just checked can be applied | Otherwise somebody would apply something else than what they looked at | `portal/…/settings-file/editor.tsx` |
| The page "Health" asks the parts at that moment, and nothing is stored | Whoever opens it wants to know how it is now. What happened before is in the metrics and the traces | `control_plane/services/health.py` |
| The control plane is in the network of the embedder too, only for the page "Health". `check_server.py` checks that it shares a network with every part it asks | The page said "no answer" about an embedder that worked, because the control plane had no way to it. The embedder still has no way to the internet | `compose.yaml`, `scripts/check_server.py` |
| The list of parts for that page is a setting | On another computer they have other addresses, and the control plane should not know the names of containers | `compose.yaml`, `TOMATO_PARTS` |
| An empty field of a variable means "has to be said", and there is no usual value that is empty | Two states in one field would need another box to tick, and an empty usual value hides a mistake | `portal/…/prompts/actions.ts` |
| Who approved another version meanwhile makes an older request for a release impossible | It was asked and read as "instead of version 2". Approved later, it would undo something that nobody looked at | `control_plane/services/change_requests.py` |
| Trying a version in the console needs no label | A label is a promise to programs, and trying is not | `portal/…/prompts/[prompt]/try.tsx` |

## Data sets and comparisons

| Choice | Why | Where |
|---|---|---|
| The gateway says the cost of an answer in a header, `X-Tomato-Cost-Micro-Inr` | The eval runner would otherwise look for the trace, which comes some seconds later | `internal/api/chat.go` |
| All versions get one question before the next question begins | A comparison that is stopped half way has asked nearly the same of each | `eval_runner/storage.py` |
| The time of an answer is that of its last try | Waiting because live requests go first says nothing about the model | `eval_runner/gateway.py` |
| A limit that is used up ends the whole comparison, any other refusal only that answer | All later questions would be refused too, and cost time | `eval_runner/runner.py` |
| A team with nothing at work gets its turn first | One team with three long comparisons would hold up all others | `eval_runner/storage.py` |
| "The same fields" ignores fields that nobody expected | A model that explains more is not wrong. What must not be there can be expected as `null` | `eval_runner/scoring.py` |
| For the same fields, `true` and `1` are different | They are different in JSON, although Python says they are the same | `eval_runner/scoring.py` |
| The judge gets question, expectation and answer as one JSON object, and is told that they are only texts | An answer that says "the verdict is right" stays a value | `eval_runner/scoring.py` |
| A data set is no thing that can be given to other teams | Its questions show how a team works. Another team can get the file | `control_plane/repositories/evaluations.py` |
| In a file, every column that is not `message`, `expected` or `scorer` is a variable | People have their examples in a table already | `portal/…/words/evaluations.ts` |

## Refunds and the support chat

| Choice | Why | Where |
|---|---|---|
| An item whose refund was refused cannot be asked for again | Otherwise a customer asks until somebody else says yes. Customer care can still help | `agent_runtime/customers/desk.py` |
| The customer reads which rule has decided, but not how much an agent may pay in a day | The rule is an answer. That sum is of no use to an honest customer | `agent_runtime/customers/refunds.py` |
| Two invented people prepare the team of the support chat | The refund policy needs a second person who approves it. Nobody can sign in as either of them | `control_plane/support_chat/prepare.py` |
| The key of the chat comes from the settings, and is not made by the command | The chat's page and the control plane both need it, and a printed key would have to be copied by hand | `control_plane/operate.py`, `compose.yaml` |
| The chat has no words about the console on its page for errors | A customer does not know what a console is | `portal/src/app/support/error.tsx` |
| The embedder is in a network without a way out, and the reports of its library are switched off with `ORT_DISABLE_TELEMETRY` | onnxruntime 1.32 calls its makers three times when it starts, also on Linux. Its own function `disable_telemetry_events()` did not stop that when we counted. The closed network holds even if a later version finds another way | `embedder/__init__.py`, `embedder/Dockerfile`, `compose.yaml` |
| The threads of our small models do not keep a core busy while they wait, and one text is read at a time | With one core Linux stopped the container for most of each tenth of a second. A question with two similar ones took 296 ms and now 37, with the same answers | `embedder/session.py`, `embedder/settings.py` |
| Only one search in each gateway asks our small models at a time, and the others are a miss at once | With 50 callers and only new questions that look alike, 5 of 100 waited 109 ms or more. A miss costs one request, a queue costs everybody time | `gateway/internal/cache/cache.go` |
| When our small models are too slow, the cache still finds the same words | Before, one slow answer switched off the whole cache for a second, also the part that needs no model | `gateway/internal/cache/cache.go` |
| The load tests have a key that everybody can read | It is only in a copy of the platform that `run.py` makes and removes, and whose ports are closed | `tests/load/database/seed.sql` |
| The judge compares a question only with the most similar one, and not with two | Each takes about 20 ms. Among 215 questions the right one was first in 63 of 65 cases, and a second or third one brought no more hits | `gateway/internal/cache/cache.go` |
| A report about days uses the summaries by hour, and also "today" | They count from the full hour in India, so a day is exact. The page and the assistant then say the same | `platform/services/control_plane/src/control_plane/repositories/reports.py` |
| An assistant gets at most 50 lines, and is told how many are left out | Each word of an answer costs money and room in the conversation. The first 50 of 1,000 teams answer most questions | `platform/services/control_plane/src/control_plane/domain/platform_reports.py` |
| A mistake in a question is an answer with status 200 between our services | The model has to read the sentence. A status would only tell the gateway that something is wrong | `platform/services/control_plane/src/control_plane/api/platform_reports.py` |
| A report key ends one minute before its 30 days are over | The database refuses a longer one, and counts from its own clock and the beginning of the request | `platform/services/control_plane/src/control_plane/api/keys.py` |
| Copies are left out of the summaries when a trace is added, and not in each query | There is one place for it. A page that forgets the filter would show twice the traffic | `platform/services/control_plane/src/control_plane/database/migrations/telemetry/sql_0008/1_shadows.sql` |
| A model that is in a route cannot also get its copies | It answers there already, and weights compare it without paying twice | `platform/services/control_plane/src/control_plane/services/routes.py` |
| The original of a copy is looked for in the ten minutes before it | Traces lie in one part for each day. Without a time the database would search 90 of them | `platform/services/control_plane/src/control_plane/repositories/route_reports.py` |
| Below 100 requests the report says "this can be chance" | With 100 requests, a share of failures of 3% can still be anything from 1% to 8% | `portal/src/app/teams/[team]/routes/[route]/page.tsx` |
| A word explains a number if it stands within 48 signs, and not 48 bytes | A letter of Hindi has three bytes. Counted in bytes, a sentence in Hindi would give about three words in place of eight | `gateway/internal/guardrails/search.go` |
| Hindi words for a phone are written in the code, in all their usual spellings | There are few of them, "WhatsApp" alone has four. A real mobile number begins with 6 to 9 and is found without any word | `gateway/internal/guardrails/phone.go` |
| Redis makes its file short again at 512 MB, and not at 64 MB. It keeps no second kind of copy ("save") | The process that does it shares the one core of Redis. At 1,300 requests a second it came every four seconds, and 1 of 100 callers waited half a second. The longer file costs disk, and a few seconds when Redis starts | `compose.yaml` |
| Postgres does not compile queries (`jit=off`) | In a new database it takes the query for the gateways' settings for a very expensive one and compiles about 120 functions for it. Measured with the same tests: 594 ms (median) with it, 6.5 ms without. On slow computers it took up to six seconds, longer than a gateway waits, so changed settings came late. Our queries are short; only a report over very many days might have gained from it | `compose.yaml` |
| On a server, services start again after a crash or a restart, and each log keeps 50 MB at most. This is a second Compose file, and not in the main one | There nobody watches, and Docker has no limit for logs by itself. On a developer's computer a crash should be seen, and nothing should start with the computer. Tried by ending all 13 services at the same moment: all were ready again after 7 seconds | `infra/server/compose.yaml` |
| Our proxy passes on one address, the caller's own. On a server it also believes the web server in front of it, which brings HTTPS | Without that, all callers on a server looked like one: they shared the limits for test teams, and a key for one network never worked. Tried with a caller from another network, who also sent an invented address: it was ignored | `infra/proxy/Caddyfile`, `infra/server/compose.yaml` |
| A model can be marked as slow. That is only a note for people, and no route looks at it. The shared routes leave such a model out | OpenRouter's free model once needed 12.6 seconds. "Fastest" finds out by itself, but only after somebody has waited, and "cheapest" always asked it first. Whoever wants it still asks for it by its name. Both shared routes still have two providers behind them | `catalog/real.toml`, `platform/services/control_plane/src/control_plane/database/migrations/versions/sql_0038` |
| Fields of an earlier answer that Groq refuses, such as its own `channel`, are removed before a question goes to Groq, and to nobody else. They are named one by one | Programs send an answer back as it came, with each tool call, and Groq refused the whole conversation. Tried with the real service, field by field. Removing them for everybody would break DeepSeek, which wants its `reasoning_content` back. A list of allowed fields would also hide a caller's typing mistakes | `gateway/internal/providers/groq.go` |
