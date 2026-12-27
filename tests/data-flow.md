# Data flows and their tests

How we choose test cases. For each value that matters, this page lists **where it is set**, **where it is used**, and the test for each way from one to the
other. A way without a test is a gap. A new value gets its rows here in the same commit as its code.

The method is known as "all uses" data flow testing. Coverage by lines cannot replace it: a line can run in a test that never looks at what it did.

Read a row like this: "when the team is *set here* and *used there*, this test proves that the result is right."
Test files: `isolation`, `audit`, `connection`, `commands` and `migrations` are in
`platform/services/control_plane/tests/integration/database/`; `redaction`, `tracing`, `logs` in `platform/packages/common/tests/unit/`; `requests` is
`platform/packages/common/tests/integration/test_requests_and_logs.py`; `*.go` in `gateway/internal/mockprovider/`; `program` is `gateway/tests/mockprovider/`.

## The team of a request (`app.team`)

The most important value: a mistake shows one team another team's data.

| Set | Used | Test |
|---|---|---|
| To a team | Row rules, reading each of the nine team tables | isolation: `a_team_sees_only_its_own_rows_and_shared_ones` |
| To a team | Row rules, writing for another team, or with its role or route | isolation: `a_team_cannot`, ten attempts |
| To a team | Row rules, changing rows of another team | isolation: `a_team_cannot_change_rows_it_does_not_see` |
| To a team | The audit entry names another team | audit: `a_service_records_only_for_the_current_team` |
| To a team | The audit entry names no team | audit: same test, second case |
| Never | Row rules, reading | isolation: `without_a_team_nothing_is_visible` |
| Never | The audit entry names a team, or none | audit: same test, last two cases |
| Never, but a person is set | Choosing a team after signing in | isolation: `before_choosing_a_team_a_person_sees_only_their_own` |
| To a team, and a person is set | The person's other teams must disappear | isolation: `after_choosing_a_team_a_persons_other_teams_are_hidden` |
| In the transaction before | The next request on the same connection | isolation: `the_team_is_forgotten_when_the_transaction_ends` |

## A permission

| Set | Used | Test |
|---|---|---|
| By the migration | The four default roles, in every team and in the Platform team | `test_default_roles.py`, each role against a second copy of the decision |
| By a team, in its own role | Its own members and keys | every test with a team; `teams.py` does it with the team's own rights |
| By a team, in another team's or a shared role | | isolation: `a_team_cannot` |
| A `platform.` permission, outside the Platform team | | isolation: `platform_permissions_exist_only_in_the_platform_team`, with and without a team |
| In code, as a name | The same name in the database | rights: `code_and_database_know_the_same_permissions` |
| Of a person: exactly this one, others, none | May they do it? | `test_access.py` |
| Of a person | What they give to a role, a person or a key | `test_access.py`: `what_a_person_lacks_cannot_be_given_and_is_named` |
| By the platform's own user, in a default role | | rights: `nobody_changes_the_default_roles`, `nobody_adds_to_the_default_roles` |
| Of a role, at every address of the console: eight default roles, a custom one, an admin of another team, nobody | Whether the address lets them in | `test_who_may_do_what.py`, against a table written by hand |
| Of an account that is unknown, disabled, or has a password from somebody else | The same | `test_who_may_do_what.py`: `an_account_that_cannot_be_used_opens_nothing` |

## The admins of a team

`rights` is `test_rights.py`, beside `isolation`.

| Set | Used | Test |
|---|---|---|
| The last one leaves, gets another role, or everybody leaves at once | Whether a team keeps an admin | rights: `the_last_admin_stays`, four ways |
| Their account is disabled: one, two together, one after the other | The same | rights: `an_account_that_was_disabled_is_no_admin`, `two_admins_cannot_be_disabled_together` |
| Two remove each other at the same moment | The same | rights: `two_admins_who_remove_each_other` |
| A role that is only called Admin; the shared Admin in the Platform team | Whether they count as one | rights: `an_admin_role_of_their_own_does_not_count`, `only_its_own_admin_role_counts_in_the_platform_team` |
| Never, or the team is disabled | Whether people can leave | rights: `a_team_that_never_had_an_admin_is_left_alone`, `a_disabled_team_needs_no_admin` |

## A login token

`login` is `test_login.py`, `door` is `test_person_access.py`, `accounts` is `test_accounts.py`.

| Set | Used | Test |
|---|---|---|
| By the login service, with either kind of key | Who is asking | login: `a_good_token_says_who_it_is`, `a_key_of_the_other_kind_works_too` |
| By somebody else: other maker, audience, key, kind of signature; none; ended; from the future; changed; nonsense | The same | login: `a_token_with_one_wrong_claim_is_refused` and the seven tests after it |
| Its end and beginning, five seconds off | The same | login: `clocks_may_differ_a_little` |
| Its key: known, new, withdrawn, invented fifty times, with the login service away | Whether we ask the login service | login: "When the login service is asked for its keys", seven tests |
| Of a person: a member, with the right and without, of another team, of the Platform team, of both | The door of a team | door: "In a team", "The Platform team" |
| The role, changed or taken away after the login | The next click | door: `a_role_that_changes_counts_at_the_next_click` |
| The team in the address: disabled, of somebody else, invented | The door | door: `a_disabled_team_is_gone`, `another_team_looks_like_one_that_does_not_exist` |
| An address without a rule | The start of the service | `test_apps.py`: `an_address_that_forgot_its_rule_stops_the_start` |
| Every address through which the platform looks into a team | What it sees, beside a second team with the same kind of data | `test_every_address.py`: `the_platform_sees_of_a_team_what_the_team_sees` |
| A change: saved, impossible, broken off while saving | The answer | door: `what_was_not_saved_is_never_called_done` |

## A pass for the playground

`issue` is `test_console_passes.py`, `rules` is `test_passes.py`, `snapshot` is `test_snapshot.py`. In Go: `pass_test.go`, `prepare_test.go`, `store_test.go`, and one test with a whole gateway.

| Set | Used | Test |
|---|---|---|
| By the control plane: the person, the team, the end | The gateway | rules: `the_example_of_the_contract`; Go: `APassOfTheControlPlane`. Both use the same example |
| Who asks for one: each role, somebody of another team, of the platform | Whether they get it | issue: `who_gets_one`, `nobody_gets_one_for_a_team_they_are_not_in` |
| Its age: the first and the last moment, one later | The same request | Go: `APassOfTheControlPlane` |
| Forged in 15 ways: another signer, another team, a login token, "needs no signature" | The same | Go: `PassesThatNobodyShouldBelieve` |
| The role of the person: changed, removed; the person or team disabled | The next request | snapshot: `who_may_come_with_a_pass`; Go: `WhatAPassDoesNotSay`, `APersonWithAPass` |
| The signing key: none, one, two, others in another order, wrong ones | The gateways' settings; the start | rules: "A wrong key"; snapshot: `other_pass_keys_are_newer_settings` |
| A signer or a person whom the gateway does not know yet | It asks for newer settings first | Go: `SomebodyWhoJoinedAMomentAgoIsFound`, `APassThatCannotBeCheckedIsNotCalledWrong` |
| No key: in the trace, the bill, the log, the count for each minute | What each says instead | Go: `TheTraceAndTheBillOfAPerson`, `TheLogLineOfAPersonWithAPass`, `WhatAPersonWithAPassMayDo` |

## An account

`service` is `test_login_service.py`.

| Set | Used | Test |
|---|---|---|
| By the first sign-in: the named address, another one; with an admin already there, or a disabled one; with sign-up open | Whether the Platform team gets its first admin | accounts: the first five tests |
| By the first sign-in, while the login service is slow and the page asks for other things too | The same | accounts: `the_first_admin_gets_in_although_a_page_asks_many_things_at_once`; `portal/src/app/sign-in/actions.test.ts` |
| By an admin: new, there already, only at the login service, with a mistake in each field | The login service and our table | accounts: `an_address_can_have_only_one_account`, `an_account_that_exists_only_at_the_login_service_is_taken_over`, `a_wish_with_a_mistake_names_the_field`; service: `an_account_that_is_there_already_is_taken_over` |
| The temporary password | The first click, and nowhere else | accounts: `a_new_account_must_change_its_password_first`, `the_log_says_who_and_never_the_password` |
| Disabled, by themselves, as the only admin, by somebody who may do less | The next click | accounts: "Forgotten passwords and disabled accounts" |
| Every wrong answer of the login service, or none | What the person and our log are told | service: `any_other_answer_means_that_it_does_not_work`, `a_broken_connection_means_the_same` |

## A change in the console

Each goes through the API as a signed-in person: into the table, into the audit log with "before" and "after", and out again through the list. `members` is `test_members_and_roles.py`, `keys` is `test_console_keys.py`,
`policies` is `test_policies.py`, `routes` is `test_console_routes.py`, `platform` is `test_platform_teams.py`.

| Set | Used | Test |
|---|---|---|
| A person: new, already there, without an account, removed | The list; their next click | members: "People" |
| The role of a person or key: own, shared, of another team, invented, of the Platform team | The same | members: `a_role_of_another_team_does_not_exist`, `in_the_platform_team_only_its_own_roles_are_given`; keys: `a_key_never_gets_more_than_its_maker_has` |
| Rights that the giver lacks: in a role, by giving it, by changing or removing who has more | Whether it is allowed | members: `nobody_gives_or_takes_more_than_they_have`, `a_role_never_gets_more_than_its_maker_has` |
| A role in use: by a person, a key, a revoked key | Whether it can go | members: `a_role_that_a_key_has_or_had_stays` |
| A new key | The answer once; its hash in the table; no list, no log, no copy in between | keys: `a_new_key_is_shown_once_and_kept_as_a_hash`, `no_answer_of_the_console_may_be_kept` |
| An own key: made, revoked by its owner, a colleague, an admin; its owner leaves | Whether it works | keys: "A person's own key" |
| A budget: 0, only tokens, at the cap, one above it, none; removed with and without a cap | The gateway's next settings | policies: "Budgets"; rights: `a_team_removes_its_budget_but_never_its_cap` |
| What was spent: today, this month in India, the month before, by another team | The three lines of the page | policies: `what_is_spent_comes_from_the_ledger` |
| A cap: first, higher, lower, below the budget, without a budget | The budget | platform: `a_cap_can_be_set_and_lowered_and_not_raised` |
| Topics: twice in other letters, too many, too long, a number | The gateway's next settings | policies: "Guardrails" |
| The models of a route: working, switched off, of the mock provider, twice, none | The same | routes: `a_route_that_would_not_work`, `the_models_that_a_team_can_use` |
| The default route: own, shared, of another team, removed while it is used | What a request without a name gets | routes: `the_default_route`, `routes_of_others_cannot_be_used`; platform: `the_route_that_everybody_falls_back_to_stays` |
| A team: disabled and back; the Platform team | Its people and keys | platform: "Teams" |
| An admin from the platform | What the team's admins see | platform: `the_teams_admins_are_told_about_an_admin_from_the_platform` |

## A request that needs a second person

In `test_change_requests.py`: from the team's form, through the list of the Platform team, to the cap that the gateway gets.

| Set | Used | Test |
|---|---|---|
| A bigger cap: higher by one millionth of a rupee, the same, without a cap, without a reason | Whether it can be asked for | `a_wish_that_makes_no_sense` |
| Who asks: each role, a member of another team | The same | `who_may_ask` |
| Who decides: the asker, each role of the Platform team, a team's admin | The cap | `nobody_decides_about_their_own_wish`, `who_may_decide` |
| Approved, refused, withdrawn, asked twice | The cap, the list, the audit log | `from_the_wish_to_the_bigger_budget`, `a_refusal_says_why_and_changes_nothing`, `only_the_person_who_asked_can_withdraw`, `one_request_for_the_same_cap_at_a_time` |
| The cap changes between wish and decision | Nothing is approved, and the wish still waits | `nobody_approves_a_step_that_changed_meanwhile` |
| Six decisions at the same moment | One counts | `two_decisions_at_the_same_moment_count_once` |
| The same, written directly into the database by a service with a mistake | It refuses | "What the database refuses by itself" |

## A provider account

`flow` is `test_provider_accounts.py`, from the form to the settings of a gateway. `where` is `test_addresses.py`. Go: `addresses_test.go`, `connection_test.go`, `credentials` in `prepare_test.go`, and two tests
with a whole gateway.

| Set | Used | Test |
|---|---|---|
| Whose: a team's, the Platform team's, one that came with the installation | Who can use it before and after the approval | flow: `a_team_adds_an_account_of_a_provider_we_know`, `the_platform_team_tries_its_own_and_then_everybody_has_it` |
| New, waiting, approved, refused, repaired, taken back | The settings of the gateways: with or without it | flow: `a_refused_one_can_be_repaired`, `what_is_approved_stays_and_a_new_model_waits`, `the_platform_takes_the_approval_back` |
| Its address: public, inside, both, unknown, without https, 60 written in other ways | Saving it | flow: `an_address_that_we_refuse`; where: all |
| The same, when the name points somewhere else later | The gateway's connection | Go: `WhereACustomModelMayBe`, `TheConnectionOfCustomModels`, `ACustomModelInOurOwnNetworkIsNotAsked`, `ACustomModelOnThisComputer` |
| Its key and its extra headers: present, none, impossible in a header, replaced, kept while the address changes | The database, the gateway; never an answer or a log | flow: `the_key_opens_only_for_its_address_and_is_never_shown`, `the_key_does_not_move_to_another_address`, `a_key_that_no_header_can_carry`; browser: `secrets.spec.ts` |
| The encryption key: ours, another, two at once | The account works or is switched off | Go: `AKeyIsReplacedWhileEverythingRuns`, `ABrokenKeyOfACustomModel`, `ACustomModelWithAnotherAddressIsSwitchedOff`; `test_sealing.py` |
| Its name: that of an account, of a team, of one that the person cannot see | Whether it is accepted | flow: `names_that_somebody_has_already`; `test_catalog.py`: `a_custom_model_with_the_name_of_a_provider` |
| Who decides: who prepared it, who asked | Whether it opens | flow: `nobody_approves_what_they_prepared_or_asked_for` |
| The same, written directly into the database by a service with a mistake | It refuses | flow: `the_database_keeps_the_rules_too` |
| Somebody of another team, with the id | "There is no such account", at every address | flow: `another_team_cannot_reach_it` |

## An audit entry

| Set | Used | Test |
|---|---|---|
| Who wrote it, by the database | Reading the log | audit: `an_entry_records_who_really_wrote` |
| The kind of action, by a service | The list of allowed kinds | audit: `a_service_records_only_its_own_kinds_of_action` |
| The hash of the entry before | Checking the chain | audit: twelve writers at once; every column edited; entry removed, moved, reordered |
| The time | The hash, when checked in another time zone | audit: `the_chain_is_whole_in_every_time_zone` |
| In a transaction that fails | The log | audit: `an_entry_disappears_with_the_change_it_describes` |
| 101 entries, and exactly 50 | The pages of the console | `test_audit_pages.py`: `page_after_page_nothing_is_missing_or_twice`, `a_last_page_that_is_just_full` |
| By every address of the console that changes something | The log: exactly this action, by this person | `test_every_change_is_recorded.py` |
| By somebody of another team | The name beside the entry | `test_audit_pages.py`: `an_entry_says_who_did_what_to_whom` |
| The last entry removed, or written anew | The service log, within the hour | `test_audit_pages.py`: `a_lost_end_of_the_log_is_noticed_within_the_hour` |

## A password or key

| Set | Used | Test |
|---|---|---|
| In the environment | Logging in | connection, commands |
| Missing or empty | The start | `test_settings.py`, `test_users_and_migrations.py`, commands |
| Wrong | `/ready`, and the log line about it | connection: `not_ready_with_a_wrong_password` |
| In the environment | Any log line, in a message, field, error, crash or library | requests: `planted_secrets_are_never_written` |
| By a caller, in a header or address | Any log line | same test |
| By a caller, in a header | The mock provider's list of requests | `request_log_test.go`: `TheKeyIsHidden` |
| At the creation of a database user | The database's own log | migrations: `the_server_never_sees_a_password` |
| Typed into the console: a password, also a wrong one, a new one, the key of a custom model | The logs of all services, and every file on their disks | `portal/e2e/secrets.spec.ts` |
| Shown in the console once: a temporary password, a new key | The same | the same test |
| By the login service, in the cookie; by the control plane, as a pass for the playground | The same | the same test |

## Personal data in our logs

| Set | Used | Test |
|---|---|---|
| Phone, email, Aadhaar, PAN in any spelling | A log line | redaction: examples, and the edges of each rule |
| A number that only looks similar | A log line | redaction: `ordinary_text_is_left_alone` |
| Any text at all | A log line | `test_redaction_properties.py`: rules checked with invented values |

## Personal data in a request

Tests are in `gateway/internal/guardrails/`.

| Set | Used | Test |
|---|---|---|
| Phone, email, Aadhaar, PAN: every way to write them, also with Hindi or wide digits and invisible signs | Finding it | `PersonalDataIsFound` |
| A number that only looks similar, in 26 ways | It stays | `OrdinaryNumbersStay`, `WhichSignsMayTouchANumber` |
| A check digit: right, and every single wrong digit | Aadhaar without a word near it | `TheCheckDigit` |
| A word: near, too far, before, behind, inside another word | Ten or twelve digits that could be anything | `AWordCountsOnlyNearTheNumber`, `PersonalDataIsFound`, `OrdinaryNumbersStay` |
| In every place of a request: text, part, unknown field, name of a field, tool, schema, arguments | What the provider gets | `PersonalDataIsHiddenEverywhereInARequest` |
| Recognised in one place only | All other places | `AValueThatIsKnownOnceIsHiddenEverywhere` |
| In a picture, in speech, in a signature | They stay whole | `WhatMustNotBeTouched` |
| By the model, in an answer cut at every two places | What the caller gets | `APlaceholderMayBeCutAnywhere`, `TextsThatGrowTogetherAreKeptApart` |
| By the model, unfinished at the end; the stream breaks | Nothing is lost, an error stays an error | `NothingHeldBackIsLost`, `ABrokenStreamStaysBroken` |
| By the model, a placeholder that is not ours | It stays | `RestoringLeavesWhatIsNotOurs` |

## A blocked topic

| Set | Used | Test |
|---|---|---|
| By a team: one word, two words, in Hindi, only signs, none | A message of a user | `topics_test.go`: `BlockedTopics`, `ATeamWithoutTopicsBlocksNothing` |
| A common topic under each of its names, one we have no list for, one in capitals | Its related words; 82 questions about eight topics, 70 harmless ones | `related_words_test.go`: all three |
| In a message by each of the five roles | Only the user's counts | `OnlyUsersCanBringUpATopic` |

## A group of checks and its policy

| Set | Used | Test |
|---|---|---|
| Keys of five kinds, attempts in two languages, commands, code, links; beside each a harmless text that looks alike | One check | `check_test.go` |
| "Refuse", "hide" and "note" for a question, an answer, a streamed answer cut at every place, and both sides of a tool | What the model and the caller get, the trace | `pipeline/policies_test.go` |
| A word that the policy refuses, in a stream that has begun | The last event, the code in the trace | `api/trace_test.go`: `AStreamThatAPolicyStops` |
| By a team, by the Platform team for all and for chosen teams; by a team for others | The settings of the gateways, or a refusal | `test_guardrails.py`, `test_snapshot.py` |
| Patterns that Go cannot read, and lists that do not belong to a check | Refused in the form | `test_checks.py`, `words/checks.test.ts` |
| A moderation model and a web service that find "attack" bad; one that is too slow, talks nonsense, is gone, or may not get such data | Question and streamed answer; refused or let through, as the check says | `pipeline/outside_checks_test.go` |
| Texts from old traces, by a user, an instruction, a model and a tool | What a group would have done | `api/try_checks_test.go`, `words/trial.test.ts`, browser: `guardrails.spec.ts` |
| Findings of two teams, one trace sent twice, a mark for a false alarm by the wrong team | The page of the team, the page of the Platform team | `test_findings.py` |
| An invented key, and a pattern for "mock provider" | Question, whole and streamed answer, the page of the trace; a team under a rule of the company | browser: `guardrails.spec.ts` |

## A limit and its alerts

| Set | Used | Test |
|---|---|---|
| Each period, one second before its end and at its end, on the clock of India | The counter, "begins anew at" | `limits/drawn_test.go`: `EveryPeriodBeginsAndEndsInIndia` |
| Two persons, an application, two models; a limit of 0, of money, tokens and requests | Who is refused, which model answers, what the refusal says | `limits/drawn_test.go`, `pipeline/limits_test.go` |
| Use below 75%, over several steps at once, the same step twice | One alert for each step | `limits/drawn_test.go`: `AlertsComeOnceForEachStep` |
| By a team, by the Platform team for all and for chosen teams; changed by a team that it is for | The settings of the gateways, or a refusal | `test_limits.py` |
| About a provider account: that has something left, that has nothing left, that does not exist | Which account answers, the refusal, the page of the account | `pipeline/limits_test.go`: `AnAccountWithNothingLeftIsPassedOver`, `test_limits.py`, browser: `limits.spec.ts`, `providers.spec.ts` |
| The same alert twice, a channel that does not answer, an address inside our network, a channel of another team | The chat room, the page of the team | `test_limits.py` |
| Two requests with a limit of two | The refusal, the page "Budgets", "My access" | browser: `limits.spec.ts` |

## A JSON schema of a caller

| Set | Used | Test |
|---|---|---|
| Right; wrong in nine ways, two of them attempts to read something of ours | Before a provider is asked | `format_test.go`: `ASchemaThatCannotBeUsedIsTheCallersMistake` |
| Not at all, any object, a schema | The answer: right, wrong in eight ways | `AnAnswerIsCheckedAgainstTheSchema`, `AnyJSONObject`, `WithoutADemandThereIsNoFormat` |
| With parts that double the work, in three ways | The time of a check | `AFewLinesOfSchemaCannotKeepUsBusy`, `ALargeButHonestAnswerIsChecked` |
| Its bytes, levels and pattern parts, and the levels of an answer: at the limit and one above; a hundred honest patterns | The refusal, before it takes memory | `HowLongAndDeepASchemaMayBe`, `AnAnswerMayNotBeTooDeep`, `AllPatternsOfASchemaCountTogether`, `AHundredFieldsWithPatternsAreFine` |
| By as many callers as there are cores, and one more | When the last one is checked | `OneCheckAtATimeForEachCore` |

## The trace id

| Set | Used | Test |
|---|---|---|
| By the caller, valid | Every log line of the request, and the answer | requests: `all_lines_of_a_request_share_the_callers_trace` |
| By the caller, wrong in eight ways | A new one is made | tracing: `anything_else_starts_a_new_trace` |
| By us | The error that a caller sees, and our log line about it | requests: `an_error_tells_the_caller_only_an_id` |

## The time a request took

| Set | Used | Test |
|---|---|---|
| Start and end of a request | The log line and the metric | requests: `the_reported_time_is_exact`, with a pretend clock |

## A chat request to the mock provider

| Set | Used | Test |
|---|---|---|
| The model name | Which behaviour is chosen, plain and streamed | `chat_test.go`, `failures_test.go`, `tool_call_test.go` |
| The messages | The token count | `answer_test.go`: text, parts, none |
| `stream`, `include_usage` | The form of the answer | `streamed_answer_test.go` |
| The tools, or none, or a tool's result | A tool call, a refusal, or words | `tool_call_test.go` |
| The moment it arrived | When each word leaves, also of an answer that lasts a minute | `streamed_answer_test.go` with a pretend clock; program over a real network |
| The caller's leaving | Every wait | `timing_test.go`, `plain_answer_test.go`, `streamed_answer_test.go`, program |
| A connection that dies | Each of the twelve events of a stream | `sending_test.go` |
| The body, by many callers at once | The list of requests | `request_log_test.go`, with the race detector |

## A chat request and its answer

Tests are in `gateway/internal/chat/`.

| Set | Used | Test |
|---|---|---|
| By the caller, in a field we know | Sent to a provider | `request_test.go`: `ARequestLeavesAsItCame` |
| By the caller, in a field we do not know, at any depth | Sent to a provider | same test, "unknown fields", "an agent's turns" |
| By the caller, as 0 | Sent to a provider, and not taken for "missing" | same test, "zero is not nothing" |
| By the caller, wrongly | The refusal: field, message, code | `RefusedRequests`; exactly at the limit: `ValuesAtTheLimitAreAccepted` |
| By the caller, wrongly, with personal data | Any error, because errors are logged | `AnErrorNeverRepeatsTheCallersText` |
| By a provider, in any field | Sent to the caller | `answer_test.go`: every recorded answer and every chunk |
| By us, an error's code and status | The caller's SDK, which picks an exception by them | `errors_test.go`: `EachErrorAsTheCallerSeesIt` |

## A provider's answer

Tests are in `gateway/internal/providers/`; `network` is `gateway/tests/providers/network_test.go`.

| Set | Used | Test |
|---|---|---|
| The words, thoughts and tool calls, by four real models | The caller's answer, whole and streamed | `recordings_test.go` |
| A thought inside the answer, marked by Google or not | Kept out of the words, or left alone | `differences_test.go` |
| The token count: once, twice, in every piece, without a total, without the thoughts | The count at the end, from which the cost is worked out | recordings; `FormsOfAGoodStream`, `CountingTokens` |
| The number of a tool call: given, missing | Joining its pieces | `ToolCallsInPieces` |
| The note of Gemini in a tool call of an earlier answer: its own, or missing because another model made the call | The request to Google, and to nobody else | `google_test.go` |
| An earlier answer that a caller sends back as it came: of Groq, OpenAI, DeepSeek, OpenRouter and Gemma, with fields that Groq refuses | The request to Groq, and to nobody else | `groq_test.go` |
| The end: once, twice, missing | Whether the answer is whole | `FormsOfAGoodStream`, `StreamsThatBreak`, `TwoAnswersInOneStream` |
| An error's status and words | Whose fault it is | `RecordedRefusals`, `WhoseFaultAStatusIs`, `AnswersThatAreNone` |
| `Retry-After` in both forms, or nonsense | How long the model rests | `refusal_test.go` |
| An error after status 200, before or after the first word | Whether another provider can still take over | `AFailureBeforeTheFirstWordComesFromStream`, `StreamsThatBreak`, `TheRecordedBrokenStream` |
| The time until the first word, and until the end | The limits, one millisecond before and after | `TimeLimits`, with a pretend clock |
| The caller's leaving, at three moments | The request to the provider | `WhenTheCallerLeaves`; network: `TheProviderNoticesThatTheCallerLeft` |
| The pieces of an answer, also in fields we do not know | One whole answer | `collect_test.go`; the same recordings, whole and streamed, must say the same |
| Our key | The provider's request, and nowhere else | `WhatTheProviderReceives`; network: `ARedirectIsNotFollowed` |
| An open connection | The next request | network: `ConnectionsAreUsedAgain` |

## How an attempt ended

Tests are in `gateway/internal/resilience/`. The time is always a chosen value.

| Set | Used | Test |
|---|---|---|
| Each of the nine kinds of failure, first and second attempt | What happens next, and what the breaker learns | `reaction_test.go`; it fails when a new kind has no line |
| Failures in a row, broken by a success or by nothing | Closed to open, at exactly the fifth | `FiveFailuresInARowOpenIt`, `ASuccessBreaksTheRow` |
| The last 20 calls: 9 or 10 failures, 19 or 21 calls, 30 s or just more | Closed to open | `HalfOfTheLastTwentyCallsOpenIt` |
| The end of the wait, a billionth of a second before and at it | Open to half open | `ThreeSuccessfulTrialsCloseIt`, `TheWaitDoublesUpToFiveMinutes` |
| Trials: worked, failed, unknown, three running | Half open to closed or open | `OnlyThreeTrialsAtOnce`, `ManyCallersAtOnce` |
| A result from an earlier round | Nothing | `LateResultsAreIgnored` |
| `Retry-After`: none, short, longer than we follow | How long the model rests | `Rest`, `TheLaterOfRestAndWaitCounts` |
| The last use of a name | Memory | `breakers_test.go` |

## The order of the models

Tests are in `gateway/internal/routing/`.

| Set | Used | Test |
|---|---|---|
| Tools, and the length of question and answer | Who can serve it: exactly at the limit and one token above | `WhoCanServeARequest` |
| Prices and both lengths | cheapest | `Cheapest` |
| Speeds: known, unknown, equal, none at all, five minutes old | fastest | `Fastest`, `OneInTwentyTriesAnUnknownModel`, `Speeds` |
| Scores: 0, 1, none | best_quality | `BestQuality` |
| Weights, also 0 | weighted: the shares of 20,000 sessions | `WeightsBecomeShares` |
| The session | The same model every time, also after another model leaves | `ASessionKeepsItsModel` |
| The team's own order | Every tie | in each of the tests above |

## The version of the settings

Tests are in `test_settings_version.py`, beside `isolation`.

| Set | Used | Test |
|---|---|---|
| By adding, changing and deleting | Asking for something newer | `adding_changing_and_deleting_each_give_a_new_version` |
| In every table of settings, also future ones | The same | `every_table_of_settings_is_watched` |
| By 20 changes in one transaction | Seen by others only when it is saved | `many_changes_in_one_transaction_make_one_version` |
| By a change that fails, or by reading | Nothing new | `reading_and_a_change_that_fails_leave_the_version_alone` |
| By 8 writers at once | None is lost, none waits for ever | `changes_at_the_same_time_are_all_counted` |

## A price

| Set | Used | Test |
|---|---|---|
| In the catalog, in dollars | Whole micro-rupees: exact, rounded at one half, zero | `test_catalog.py`, unit |
| In the catalog, for a new model | The row, with its rate and source | `test_catalog.py`, integration: `everything_is_added_once_and_recorded` |
| By an admin, before the catalog is read again | Stays | same file: `what_an_admin_changed_stays_and_a_new_model_is_added` |

## A budget

| Set | Used | Test |
|---|---|---|
| The cap, by the platform | The team's own limit: equal, one more, none | `test_settings_version.py`: `a_budget_stays_within_the_cap`, `a_team_cannot_raise_its_own_cap` |
| By a team: in rupees, in tokens as 0, two periods, none | The gateway's memory. 0 must stay 0, and none must stay none | snapshot: `every_budget_of_a_team_and_only_its_own`, `a_team_without_budget_and_guardrails_is_still_protected`; `prepare_test.go`: `WhatATeamMayUseAndSay` |
| A period that we do not know | The last good settings stay | `prepare_test.go`: `SettingsThatDoNotFitTogetherAreRefused` |
| A key's requests per minute: a number, none | The gateway's memory | snapshot: `a_keys_limit`, `an_applications_key`; `prepare_test.go`: `TheRequestsPerMinuteOfAKey` |

## The guardrails of a team

| Set | Used | Test |
|---|---|---|
| By a team: every field; by nobody | The gateway's memory | snapshot: `the_guardrails_of_a_team`, `a_team_without_budget_and_guardrails_is_still_protected`; `prepare_test.go`: `WhatATeamMayUseAndSay` |
| A topic that is no text, in five ways | It is not stored | snapshot: `a_topic_that_is_no_text_is_not_stored` |
| A mode for personal data that is unknown or missing, as in an old copy | The settings are refused, because guessing could let a phone number out | `prepare_test.go`: `SettingsThatDoNotFitTogetherAreRefused` |

## The settings

Tests are in `gateway/internal/config/`; `snapshot` is `test_snapshot.py`, beside `isolation`.

| Set | Used | Test |
|---|---|---|
| In the database, every kind of row | The contract, and so the gateway | snapshot: `a_snapshot_follows_the_contract` |
| The version a gateway has: the newest, an older one, none | A short "nothing newer", or everything | snapshot: `only_newer_settings_are_sent` |
| A provider or model switched off, without a price, or with a newer price | The models, and the targets of every route | snapshot: `what_is_switched_off_disappears_also_from_routes`, `a_model_without_a_price_is_left_out`, `models_and_shared_routes` |
| A team's default route: own, none, no shared one either | The team, its routes and its keys | snapshot: `a_team_without_a_choice_uses_the_shared_default_route`, `without_a_default_route_nothing_half_finished_is_sent` |
| A team disabled | The same three | snapshot: `a_disabled_team_disappears_with_its_routes_and_keys` |
| A key's end: revoked, expired, both, later | Whether it is sent | snapshot: `keys_that_have_ended_are_left_out` |
| A person's role: changed, removed; the person disabled | Their own key | snapshot: `a_persons_key_follows_the_person` |
| The token of a service: right, wrong in ten ways, another's | Whether it gets an answer | `test_service_access.py`; snapshot: `only_the_gateway_may_ask` |
| By the control plane, any field of the contract | The gateway's memory | `document_test.go`: the example of the contract, read and written again, is the same |
| By the control plane, not fitting together, in ten ways | The last good settings stay; at the start, there are none | `prepare_test.go`, `BadSettingsNeverReplaceGoodOnes`, `BadSettingsAtTheStart` |
| A provider's key: present, missing, not needed | Whether its models exist | `prepare_test.go` |
| A route's team: own, another's, none | Finding a route by name | `ATeamFindsItsOwnRoutesAndTheSharedOnes`, `ATeamsOwnRouteHidesASharedOneWithTheSameName` |
| A key made a moment ago: before, during and after a question to the control plane | Finding it | `store_test.go` |
| The version we have | The question for a newer one | `control_plane_test.go`, `AKeyMadeAMomentAgoIsFound` |

## The copies of the settings, and what gateways tell each other

"Announcer" is `test_announcer.py`, "Redis" is `test_announcing.py` with a real Postgres and Redis, "whole" is `several_gateways_test.go`.

| Set | Used | Test |
|---|---|---|
| The settings version: changed, the same, unreadable | Whether a message is sent, once | announcer: `each_version_is_announced_once`, `a_failure_is_logged_once_and_made_up_for`; Redis: `a_revoked_key_is_announced_and_missing_in_the_copy` |
| The age of the copy: just under and at 60 s | Whether it is stored again | announcer: `after_a_minute_the_copy_is_put_there_again` |
| Sealed in Python | Opened in Go | `TheControlPlanesSealIsUnderstood` |
| A sealed copy: each byte changed, cut at each length, another key | It is refused | `EveryChangeIsNoticed` |
| The encryption key: missing, no base64, too short, too long | The start, in both services | `test_settings.py`, `WrongKeys`; whole: `AWrongEncryptionKeyStopsTheStart` |
| The copies in Redis and on disk: good, changed, not settings, missing, in eight combinations | Which one a start uses | `WhichCopyIsUsed`; whole: `AGatewayStartsWithoutTheControlPlane`, `AGatewayStartsWithNothingButItsDisk` |
| New settings from the control plane | The copy on disk; a disk that is full | `NewSettingsAreSavedOnDisk`, `AFullDiskIsNoReasonToStop` |
| Settings we have, and an older copy | The settings stay | `ACopyIsOnlyForAGatewayWithoutSettings` |
| A key that is missing in a copy | A 503 and not a 401 | `AStartWithoutTheControlPlane` |
| The message "changed": once, three times, nobody takes it | One question | `ChangedSettingsAreSignalled`; whole: `ARevokedKeyStopsWorkingSoonOnEveryGateway` |
| A breaker that opens: by failures, by the chaos header, by a message | Whether others are told | `TheOthersAreToldOnce`, `ChaosIsNotToldToOthers`, `WhatAnotherGatewayFoundOut` |
| The period in a message: shorter, longer, a day, zero, negative, too large for a number | Until when the model is left alone | `TheLongerPeriodCountsWhenBothKnow`, `NobodyCanCloseAModelForLong`, `StrangeMessagesAreIgnored` |
| Who sent it: we, another gateway | Whether it counts | `ABrokenModelIsToldToTheOthersOnly`; whole: `OneGatewayWarnsTheOthersOfABrokenModel` |
| The address of Redis: with a number of connections, without | How many a gateway opens | `HowManyConnections` |
| Redis: away, back again | Later messages arrive, and no request waits | `ItWorksAgainAfterRedisWasDown`, `TellingNeverWaits` |

## An API key

Tests are in `gateway/internal/auth/`; `operate` is `test_operate.py`, beside `isolation`.

| Set | Used | Test |
|---|---|---|
| By us, new | The form that the gateway checks; the hash we store | `test_keys.py` |
| By us, new | The terminal once, and never a log, the audit log or `repr` | operate: `a_team_gets_a_key_and_loses_it`; `test_keys.py` |
| Revoked: once, twice, by the wrong team | Whether it works, and since when it does not | operate: `a_team_gets_a_key_and_loses_it`, `revoking_is_limited_to_the_named_team` |
| Revoked, then changed by the database user of a service | Whether it can come back | `test_rights.py`: `a_revoked_key_never_works_again` |
| Made in the name of oneself, of somebody else, of nobody | The person whose role it has | `test_rights.py`: `nobody_makes_a_key_in_the_name_of_somebody_else` |
| In the header, in twelve wrong forms | A 401, without asking the control plane | `WhatDoesNotLookLikeAKeyIsRefusedWithoutAQuestion` |
| In the header; the control plane cannot be asked | A 503, never a 401 | `AKeyThatCannotBeCheckedIsNotCalledWrong` |
| Its end: a billionth of a second before, and at it | Whether it works | `AKeyEndsAtItsTime` |
| Its uses, its owner's kind and role | Whether it may ask a model | `WhoMayAskModels` |

## One request through the pipeline

Tests are in `gateway/internal/pipeline/`, with pretend providers and a pretend clock.

| Set | Used | Test |
|---|---|---|
| The name in the request: a model, a route, a route of another team, one for tests, unknown | Which models are asked, in what order | `choose_test.go`: ten meanings, five refusals |
| Every kind of failure, whole and streamed | The next attempt, and what the caller gets | `WhatHappensAfterAFailure` |
| The time of arrival | Whether another attempt begins: at 30 s, and a billionth of a second before | `NoAttemptBeginsAfterThirtySeconds` |
| The end of a stream: whole, broken off, caller left | What the breaker learns | `WhatTheBreakerLearnsFromAStream` |
| A break in the middle of a whole answer | A second attempt, without mixing the two | `ABreakInTheMiddleOfAWholeAnswerIsHidden` |
| The rest that each provider wants | `Retry-After` when all fail | `EveryProviderFails` |
| The chaos header | The breaker of this key, and of nobody else | `Chaos` |
| The places of a model | Whether it is asked; given back when the stream ends | `AModelHasALimitedNumberOfPlaces` |
| The time to the first word | The order of the strategy "fastest" | `TheFastestIsLearned` |

### What it costs

| Set | Used | Test |
|---|---|---|
| The estimate: from the question, `max_tokens`, more than the model can read | The reservation, and the first line in the journal | `bill_test.go`: `WhatARequestCosts`, `AnEstimateIsNeverMoreThanAModelCanRead` |
| The provider's count: there, missing, all zeros, below zero, absurdly large, never sent because the answer broke off or the caller left | What is settled, the record, the caller's `usage` | `WhoPaysWhenItGoesWrong` with eleven endings, `WhichCountsOfAProviderAreBelieved`, `ACallerWhoLeavesDuringAWholeAnswerPaysForItsBeginning`; whole: `ACallerWhoLeavesPaysForWhatTheySaw` |
| The model that answered: the first, another, none | Whose price counts; nothing to pay | `WhoPaysWhenItGoesWrong` |
| A refusal: too many requests, no money, no tokens, for a day, a month, all time, all test teams | The words, `Retry-After`, the headers | `TheLimitsRefuse`; `api`: `TheLimitIsTold`, `ABudgetIsCountedForWholeAndStreamedAnswers` |
| Limits that cannot be checked; that go away before settling | A 503; the journal | `WithoutLimitsNobodyIsAnswered`, `UsageThatRedisDoesNotTakeIsInTheJournal` |
| The usage record | The ledger, by the contract | `gateway/internal/records/usage_test.go` |

### What may leave, and come back

| Set | Used | Test |
|---|---|---|
| Personal data in the question, for a team that hides and one that refuses | What the provider receives; the answer, whole and streamed; the refusal, without the value | `inspect_test.go`; whole: `NothingPersonalLeavesTheHouse` searches the mock provider's list |
| A blocked topic, a schema that is wrong itself | The refusal, before anything is reserved or asked | `ARequestThatMustNotLeave` |
| An answer that must follow a schema: right, wrong, right after a repair, wrong again, a repair that fails, breaks off, is not wanted, comes too late, whose caller leaves; a tool call | The answer or a 422; how many calls are paid | `repair_test.go`: eight cases, each whole and streamed; `NoRepairBeginsAfterThirtySeconds` |
| The wrong answer, with personal data that the model made up | The message that asks for a repair | `WhatTheModelIsToldForARepair` |
| A whole answer that leaves as a stream | Each field in the pieces | `AReplayedAnswerIsTheSame` |

## Places and shares

`gateway/internal/overload/overload_test.go`: exactly at the limit and one above; given back once, twice, never; 200 callers at once, with the race detector.

## A call from outside

Unit tests are in `gateway/internal/api/`; `whole` is `gateway/tests/gateway/`, a running gateway with a pretend control plane and the mock provider.

| Set | Used | Test |
|---|---|---|
| The key, the chaos header, the session, the body: right and wrong | The refusal, or the question for the pipeline | `RequestsThatAreRefused`, `AnotherProviderTakesOver`, `ASessionStaysWithItsModel` |
| The length of the body: at 10 MB, one byte more, not said | The refusal; the memory it counts for | `LargeBodies`, `ABodyOfUnknownLengthCountsWithTheMost` |
| The places of the gateway, of the team, and the memory: the last one taken | A 503 at once; free again afterwards | `AFullGateway`; whole: `ACallerWhoLeavesFreesTheirPlace` |
| `stream`, `include_usage` | The exact bytes that leave | `AWholeAnswer`, `AStreamedAnswer` |
| Each word, by the provider | The moment the caller gets it | whole: `WordsArriveOneByOneThroughTheGateway` |
| A failure: before the first word, in the middle, everywhere | Another provider, an error event, a 503 | whole: `EveryWayAProviderCanFail`, `ABreakInTheMiddle`, `AllProvidersFail` |
| The time limit of one read or write | The next request on the same connection | `EveryWriteHasALimitThatEndsWithIt`, `TheBodyHasALimitThatEndsWithIt` |
| A key made a moment ago, by 50 callers; with the control plane down | 200, or 503 but never 401 | whole: `ANewKeyWorksAtOnce` |
| Key, question, answer, address | The log, where they must not be | `TheLogLine`, `UnknownAddresses` |
| The sign to stop | `/ready`, the open answers, late requests | `HealthyAndReady`; whole: `StoppingLosesNoAnswer` |
| Each setting from the environment: missing, right, wrong | The start | `gateway/internal/startup/settings_test.go`; whole: `TheProgramDoesNotStart` |

## The memory and goroutines of a gateway

| Set | Used | Test |
|---|---|---|
| By a request that ends well, whole and streamed; that breaks off; whose caller leaves; whose key is unknown | The next months | `memory_test.go`: `RequestsLeaveNothingBehind`, 2,000 requests and then 8,000 more. Both planted leaks were noticed: a kept request id, and a goroutine that never ends |

## Requests per minute and budgets

Tests are in `gateway/internal/limits/limits_test.go`, with a pretend Redis that runs the real scripts, and a clock that the test moves.

| Set | Used | Test |
|---|---|---|
| Accepted requests: below the limit, at it; 60 seconds ago and a millionth of a second less; the limit lowered meanwhile | Whether one more may come, and `Retry-After` | `ExactlyAsManyRequestsAsAllowed`, `TheMinuteMovesWithTheRequests`, `ALimitThatWasLowered`, `KeysHaveTheirOwnMinute` |
| What was spent, in money and in tokens: one below the limit, at it, a limit of nothing | The next request | `TheBorderOfABudget` |
| What is reserved: by one request, by 50 at once | The same | `AnEstimateHoldsItsPlaceUntilTheRealCostIsKnown`, `ReservedTokensCountToo`, `FiftyRequestsAtOnceCannotOverspend` |
| A reservation: settled, settled twice, asked for twice, never settled, settled after it was given back, refused | What is reserved and spent afterwards | `AUsageRecordIsHandedOnOnce`, `ARequestThatIsAskedTwiceReservesOnce`, `TheReservationOfACrashedGatewayIsGivenBack`, `ARefusedRequestReservesNothing` |
| The day and the month: in India and not in London; the last second and the next; a request across midnight | Which counter counts, and when it begins anew | `EachPeriodEndsInIndia`, `ARequestCountsForTheDayOnWhichItBegan`, `ABudgetSetLaterKnowsWhatWasSpentBefore` |
| The shared allowance of test teams | Other test teams, and no real team | `TeamsCountApartAndTestTeamsAlsoTogether` |
| The usage record | The line for the ledger, once, or not at all if nothing was used | `AUsageRecordIsHandedOnOnce`, `ARequestThatCostNothingGivesItsReservationBack` |
| Every entry in Redis | Its end | `RedisForgetsWhatIsOver` |
| No answer, a silent Redis, or an unknown answer | An error, which is not a refusal | `WithoutRedisThereIsAnErrorAndNoRefusal`, `ASilentRedisIsGivenUp`, `AnUnknownAnswerIsAnError` |

### Without Redis

Tests are in `gateway/internal/limits/keeper_test.go`.

| Set | Used | Test |
|---|---|---|
| The outage: begins with a request, with a settlement, not with a caller who leaves; Redis back but not yet noticed; back; back for one record only | Who counts, and whether each record arrives once | `AnOutageCostsNobodyAnAnswerAndLosesNoMoney`, `ACallerWhoLeavesIsNoOutage`, `UsageWaitsUntilRedisHasTakenAllOfIt`, `KeepLooksForRedis`; whole: `RedisGoesAwayAndNoRecordIsLost` |
| Its length: a second below 15 minutes, at them | The next request | `AfterFifteenMinutesAGatewayGivesUp` |
| Redis is late: four times, five times, always, for this request only, while another one finds the outage; a real connection that stays silent | How often it is asked; whether the outage begins; one reservation | `ALateAnswerIsNoOutage`, `ARedisThatIsLateForEverybodyIsAway`, `OneUnluckyRequestIsNoOutageForTheOthers`, `NobodyAsksAgainOnceTheOutageHasBegun`, `ARealRedisThatSaysNothingIsAwayAfterFiveAsks` |
| Usage that Redis takes too late; that waits in a long line, with some late again; that is never taken | Counted once; no outage; the end of the outage | `UsageThatRedisAcceptsTooLateIsCountedOnce`, `RealSilenceWhileSettlingIsNoOutage`, `KeepHandsInWhatWaitsWithoutAnOutage`, `ALongLineIsHandedInDuringTheLoad`, `ARedisThatTakesNothingIsNotAskedForEver` |
| What a team used in it: below a hundredth, at it, given back | The next request of this team, and of another | `ATeamMaySpendAHundredthWhileRedisIsAway`, `ATeamWithoutABudgetHasNoneInAnOutageEither` |
| A budget that was empty before: for a day, for ever, raised since, over at midnight; a budget of nothing | The same | `AnEmptyBudgetStaysEmptyInAnOutage`, `AnEmptyDayIsForgottenAtMidnight`, `ABudgetOfNothingNeedsNoRedis` |
| The limit per minute and the number of gateways: 6 for 2, 7 for 3, 1 for 4 | Each gateway's share, `Retry-After` | `EachGatewayTakesItsShareOfTheMinute` |
| Waiting records: one below 20,000, at them | The memory; an error for the log | `AFullLineIsReported` |

## A usage record on its way into the ledger

Tests are in `platform/services/control_plane/tests/integration/database/`: `ledger` is `test_usage_ledger.py`.

| Set | Used | Test |
|---|---|---|
| By a gateway: new; twice in one delivery; again in the next; with every field, and with the fewest; an empty list | The ledger and its summary by hour | ledger: `a_record_counts_once_however_often_it_comes`, `every_field_arrives` |
| Its time: the last second of a month in India, the first moment of the next | The part of the ledger, the hour, the budget | ledger: `hours_and_months_are_those_of_india` |
| A negative number, a price that is missing | The whole delivery is refused | ledger: `a_wrong_record_is_refused_with_its_whole_delivery` |
| The spend of a team: at the first moment of a day and a month, and a second before | The counters in Redis, if they were lost | ledger: `what_a_team_has_spent` |
| The rights of three services and the parts of the table | Changing, deleting, reading | ledger: `nobody_can_change_what_is_written`, `only_the_ingester_can_add`, `a_team_sees_only_its_own_spend`, `the_parts_of_the_ledger_are_closed` |

## The trace of a request

Tests are in `gateway/internal/`: `pipeline/trace_test.go`, `api/trace_test.go`, `telemetry/queue_test.go` and `records/trace_test.go`.

| Set | Used | Test |
|---|---|---|
| By a request: another model took over; a named model, a route, none; a repair; a body nobody can read | Every field | pipeline: `TheTraceOfAFallback`, `ByWhichRouteItWent`, `TheTraceOfARepair`, `ARequestThatNobodyCouldReadHasATraceToo` |
| The end of a stream: whole, broken off, caller left; an answer that cannot be delivered | The last attempt, the status, the code | pipeline: `TheTraceOfAStream`; api: `AStreamThatEndsTooEarly`, `AnAnswerThatNobodyReceives` |
| Each result of an attempt | Its name in the database | pipeline: `HowEachResultIsNamed` |
| Personal data in the question, the names of session and model, the answer, a tool call; in requests that were refused for four reasons | The trace, where it must not be | pipeline: `NoTraceHasPersonalData`; whole gateway: `TracesArriveWithoutPersonalData`; on every disk and in all logs: `tests/privacy` |
| The length of question and answer: exactly 16 KB, a byte more; a cut inside a letter and inside a number | What is kept | pipeline: `ALongQuestionIsCut`, `ALongAnswerIsCut`, `WithoutLastNumber` |
| The times: ours, the first word, all | The trace | api: `TheTimesOfATrace`, `TheTraceOfARefusal` |
| Waiting traces: a few, 401 at once, more than our memory or Redis may hold; Redis broken | What arrives; what the log says | telemetry: `ManyRequestsAddAtOnce`, `TheOldestMakeRoom`, `OurMemoryHasABorder`, `WithoutRedisTracesAreDroppedAndCounted`, `TheLogIsNotFilledWithDroppedTraces` |
| The record | The contract with the ingester | records: `ATraceFollowsTheContract` |

### From Redis into the database

Tests are in `gateway/internal/ingester/`, with a pretend Redis and a pretend database; `whole` is `tests/contract` and `tests/chaos`, where both are real.

| Set | Used | Test |
|---|---|---|
| By a gateway: before the ingester ever ran, while it runs, three times as many as fit into one delivery | The database, and an empty line | `RecordsMoveInDeliveries` |
| The database: away, back; refuses one of many, and one without any text; goes away between two of them | The line, what is put aside, the log | `ADatabaseThatIsAwayLosesNothing`, `AWrongRecordIsPutAside`, `OnlyTheDatabaseDecidesWhatIsWrong`, `WhichErrorsAreFinal` |
| Received by an ingester that crashed | Another ingester, after a minute | `TheWorkOfACrashedIngesterIsFinished` |
| Lost: the whole Redis | A new line; the counters of the budgets | `RedisLosesEverything`, `AnEmptyRedisIsFilledWhenAllUsageIsStored`; limits: `refill_test.go` |
| The journal: a request that ended, in the same file or the next, that cost nothing, that never ended; half a line; 500 and 501 records | The ledger, once | journal: `WhatTheLedgerGetsFromAFile`, `ManyRecordsComeInSeveralDeliveries` |
| The age of a file, the file that is being written, an ingester that is away | Whether it is deleted | journal: `OnlyRestingFilesAreHandedOver`, `TheFileThatIsWrittenStays`, `AFileStaysUntilTheLedgerHasIt` |
| The token and the body: right, and in eight wrong ways | The ledger | `WhoMayAddToTheLedger`, `AGatewayHandsOverItsJournal` |
| The tables of the next days: prepared, an hour ago, failed | `/ready` | `TablesArePreparedEveryHour`, `ReadyFollowsTheTruth` |

## A trace on its way into its database

`traces` is `test_traces.py`, in the same folder.

| Set | Used | Test |
|---|---|---|
| By a gateway: new, twice, again; with every field and with the fewest | Four tables | traces: `a_trace_counts_once_however_often_it_comes`, `every_field_arrives` |
| The result: good, another model, from the cache, broken off with status 200, the caller's own mistake, nobody answered | What the dashboard counts | traces: `what_is_counted_in_a_minute` |
| The waiting time: below, at and above the end of a range; longer than all | Its range; a percentile, compared with the true one of 500 times | traces: `each_waiting_time_falls_into_its_range`, `a_percentile_from_counts_is_close_to_the_true_one`, `the_borders_of_a_percentile` |
| Wrong ones: nothing in it, no date, a missing field | Refused with the whole delivery | traces: `a_wrong_trace_is_refused_with_its_whole_delivery` |
| Its day: today, a week, 90 days, older | What is prepared, saved and dropped | traces: `days_are_prepared_and_old_ones_dropped`, `days_are_prepared_whatever_plan_postgres_chooses`, `old_traces_after_a_long_outage` |
| Minutes on both sides of an hour of India, in several deliveries; traces from before the summary by hour existed | The summary by hour, compared with the one by minute | traces: `the_hours_say_the_same_as_the_minutes`, `minutes_are_forgotten_after_a_week_and_hours_stay`; migrations: `traces_from_before_are_in_the_summary_by_hour` |
| The text of question and answer | Its own team, and not the platform | traces: `the_platform_sees_all_traces_and_no_text`, `a_team_sees_only_its_own_traces` |
| The rights of the three services | Adding, changing, deleting, preparing days | traces: `only_the_ingester_adds_traces_and_days`, `nobody_can_change_a_trace`, `every_table_with_traces_has_row_rules` |

## The report on usage

`rules` is `test_usage_report.py` in `tests/unit/` of the control plane, `report` the one in `tests/integration/database/`.

| Set | Used | Test |
|---|---|---|
| The two days: a moment before the first, its beginning, the end of the last, a moment after | Which records count | rules: `both_days_count_and_begin_in_india`; report: `both_days_count_and_no_other` |
| A team: with spend and traces, with only one of the two; none at all | Its line, the order, the sum | rules: `the_most_expensive_team_comes_first_and_the_sum_last`, `a_team_that_was_only_refused_is_shown`, `nothing_at_all`; report: `the_ledger_and_the_traces_come_together` |

## The reports in the console

`pages` is `test_report_pages.py`, `rules` is `test_reports.py` in `tests/unit/`.

| Set | Used | Test |
|---|---|---|
| The moment: ten minutes after midnight in India, exactly at the beginning of a step | Where each chart begins | rules: `ten_minutes_after_midnight_in_india`, `a_moment_that_begins_a_step_belongs_to_it` |
| Records of now, of 2 hours, 2, 10 and 40 days ago | The hour, day, week, month | pages: `the_overview_of_a_team`, `what_is_older_does_not_count` |
| A payment for a model that is gone; a request that nobody answered | Their own lines | pages: `the_overview_of_a_team` |
| A test team and a real one | The platform's page | pages: `the_platform_sees_each_team` |
| Requests of each kind; 100 that began in the same moment | The filters and pages of the list | pages: `each_filter`, `page_after_page_nothing_is_missing_or_twice` |
| A key, a person, a key that nobody knows | The name in the list | pages: `a_line_names_the_caller_and_the_team` |
| The text: of today, of 20 days ago; read by each kind of person | The page, and the audit log | pages: `reading_the_text_stands_in_the_audit_log` |
| The other database is away, or a question takes 20 seconds | What the page still shows | pages: `without_the_traces_only_they_are_missing`, `a_question_that_takes_too_long_is_stopped` |
| A month of 40 busy teams | How long each page takes | `test_report_speed.py` |

## The journal

Tests are in `gateway/internal/journal/journal_test.go`, with real files and a pretend clock.

| Set | Used | Test |
|---|---|---|
| An entry: reserved, settled, without a cost, not valid JSON; by 2,000 requests at once | The line in the file | `WhatALineSays`, `ManyRequestsWriteAtOnce` |
| Its time: now, a fifth of a second ago | Whether it is on the disk | `LinesReachTheDiskWithoutClosing` |
| The age and size of a file: just below the limit, at it | Where the next line goes | `ANewFileAfterFiveMinutes`, `ANewFileWhenOneIsFull` |
| Files of an earlier run | Whoever compares them with the ledger | `FilesOfEarlierRunsStay` |
| A disk that fails for a while, and for too long | The lines that wait; the memory; what is reported as lost | `WhatTheDiskRefusedIsWrittenLater`, `ABrokenDiskCannotFillTheMemory` |
| A folder that cannot be used | The start | `AFolderThatCannotBeUsed` |

## A test team

Anybody can ask for one, so the limits matter more than the wish. `rules` is `test_eval_team.py`; `hook` is `test_eval_hook.py`, beside `isolation`; the gateway's tests are `test_teams_test.go`
and `test_hooks_test.go`.

| Set | Used | Test |
|---|---|---|
| By the evaluator: nothing, zero, the most, in twelve wrong ways | The team's budget, limit and topics, or the refusal | rules: `what_is_accepted`, `what_is_refused_names_the_field_and_repeats_nothing`; hook: `a_team_gets_what_was_asked_for` |
| Earlier uses: one below each limit, at it, a minute later, a day later | Whether one more is allowed | rules: `the_last_one_allowed_is_allowed`, `one_more_is_refused`; hook: `one_address_can_do_only_so_much` |
| Uses by twelve callers at once | The same | hook: `the_limit_holds_when_all_come_at_once` |
| The caller's address: another one, another of the same network, invented in a header | Whose uses are counted | hook: `other_addresses_go_on_until_the_limit_for_all`, `with_ipv6_a_whole_network_is_one_caller`; gateway: `WhereACallComesFrom` |
| The new key | The answer once; the next settings; no log and no cache | hook: `the_key_is_in_the_next_settings_and_nowhere_else`, `nobody_may_store_the_answer`; gateway: `ATestTeam` |
| Its age: just under and just over 7 days | The team is disabled, and a real team never is | hook: `old_teams_are_disabled` |
| The switch: on, off, off in one of the two services | The address exists, or looks like any other that does not | rules: `the_hook_exists_only_when_it_is_switched_on`; hook: `switched_off_there_is_no_such_address`; gateway: `SwitchedOffHooksLookLikeNothing`, `WhatTheEvaluatorIsToldAboutARefusal` |
| Each answer of the control plane, or none | What the evaluator is told | gateway: `WhatTheEvaluatorIsToldAboutARefusal`, `NoTestTeamWithoutAControlPlane`, `ASilentControlPlaneIsGivenUpAfterTenSeconds` |
| The names in the list | The chaos header, one after the other | whole gateway: `AnEvaluatorsVisit` |

## A session of the console

`door` is `portal/src/proxy.test.ts`, `browser` is `portal/e2e/sign-in.spec.ts`. The others are beside their file in `portal/src/session`.

| Set | Used | Test |
|---|---|---|
| Email and password: right, one of them wrong, an account that does not exist | By the login service | `login-service.test.ts`; browser: `somebody_signs_in`, `a_wrong_password` |
| Where somebody wanted to go: a page of ours, another website in 6 ways, nothing | After signing in | `doors.test.ts`; browser: `the_page_cannot_be_used` |
| The cookie: whole, none, nine kinds of nonsense | At every page | `cookie.test.ts`, door: `a_cookie_that_is_no_session` |
| Its end: 61, 59 and 0 seconds away | Whether it is renewed | `renewal.test.ts`, door: `a_session_that_is_ending`, `asks_for_five_things` |
| By the real Supabase: a session, its end, a new password, somebody else's change of it | Whether the pretend one, which all other tests use, does the same | `test_both_login_services.py`, in every run against the pretend one, by hand against a real project |
| The login service: refuses, asks for patience, is away, answers nonsense | What a person sees | `login-service.test.ts`, door: `somebody_ended`, `while_the_login_service_is_away` |
| A copy of the cookie after signing out | Whether it can be renewed | browser: `after_signing_out` |
| A temporary password, a disabled account, an account without a team, another team | The first page | browser: four tests of these names |
| A refusal of the control plane: each kind, no answer at all, an answer that is not ours | What a page or a form says | `control-plane/answers.test.ts` |

## What the console shows of requests

`browser` is `portal/e2e/observe.spec.ts`. It sends real requests through the gateways to the pretend provider.

| Set | Used | Test |
|---|---|---|
| Amounts of money: none, zero, less than a paisa, up to crores; typed in six ways, and ten kinds of nonsense | On every page and in every form | `words/numbers.test.ts` |
| A price: usual, the highest, a millionth more, not a number | A new price and a custom model | `words/numbers.test.ts` |
| Counts, times, shares, moments: the smallest, the largest, on both sides of each change of unit | The same | `words/numbers.test.ts`, `words/times.test.ts` |
| Values of a chart: zero, gaps, one alone, 77 heights from a thousandth to a billion | Its axis, lines and dots | `components/charts/scale.test.ts`; browser: `the_numbers_of_a_chart` |
| Four requests: good, as a stream, with a failing first model, refused by a guardrail | Overview, the list with a filter, one request, its attempts | browser: `a_team_sees_its_requests` |
| The text of a request: with the right, without, from the Platform team, from another team | Who reads it | browser: `who_may_see_what_of_a_request` |
| Messages as a caller can send them: text, parts, tools, seven kinds of nonsense | The page of a request | `words/messages.test.ts` |

## What people change in the console

`browser` is `portal/e2e/govern.spec.ts`. It clicks and types what a person would, against the whole platform.

| Set | Used | Test |
|---|---|---|
| A new employee: account, temporary password, team, admin | Two pages of the Platform team, then their own first sign-in | browser: `a_new_employee` |
| An unknown address, a new role, a removal, the last admin of the team | People | browser: `an_admin_adds_somebody` |
| A role with one right, then two, then removed | Roles | browser: `a_role_of_one's_own` |
| A key with "many" requests a minute, then 600. The gateway is asked before and within two seconds after revoking | Keys | browser: `a_key_is_shown_once` |
| Rupees: "much", more than the cap, "30,000.50" | Budgets | browser: `a_team_sets_its_budget` |
| Two blocked topics between empty lines and spaces. The gateway is asked before and after | Guardrails | browser: `guardrails_are_saved` |
| Whole numbers: zero, a million written in two ways, five kinds of nonsense | Every number in a form | `words/form-values.test.ts` |
| The name of a new team, wanted by two people at the same moment; a route that is removed while somebody chooses it | One gets it, the other one hears that somebody was quicker. Nobody else ever hears this sentence | `test_platform_teams.py`, `test_console_routes.py`, beside `isolation` |
| The letter with the number 0, which Postgres cannot store, in every text of every form and in a filter | Refused as a wrong input, and nothing is changed | `test_every_change_is_recorded.py`, `test_report_pages.py`, beside `isolation` |
| A Viewer and a Developer | Which buttons they do not have | browser: `a_Viewer`, `a_developer` |
| Every page of the menu, 360 points wide, for a team and for the Platform team | No page moves sideways on a phone | `portal/e2e/sign-in.spec.ts`: `no_page_is_wider` |

## What needs two people, and who did what

`browser` is `portal/e2e/decide.spec.ts`.

| Set | Used | Test |
|---|---|---|
| A wish for ₹80,000 a month instead of ₹50,000: approved, refused with a reason, withdrawn | From the budget to the decision, to the new cap and the audit log | browser: `a_team_asks`, `who_refuses` |
| The same wish, asked by somebody who may decide about others | They cannot decide about their own | browser: `nobody_decides` |
| Two people, changes of guardrails, people and caps | Searching by kind and by person | browser: `the_audit_log_says` |
| 57 entries | Pages of 50 | browser: `a_long_audit_log` |
| 5 entries, of which the administrator of the database then changes one | The check names it | browser: `a_changed_entry_is_found` |
| Reading the messages of a request | It is in the log, with a link to the request | browser: `whoever_reads` |
| Entries as they are stored: money, times, lists, yes and no, taken away, without a name | How they are written | `portal/src/words/audit.test.ts` |

## Models and routes in the console

`browser` is `portal/e2e/models.spec.ts`. The answers come from the mock provider, through the gateways.

| Set | Used | Test |
|---|---|---|
| One model that answers, and one that always answers with an error 500 | The connection test names the reason, and who answered instead | browser: `a_team_sees_its_models` |
| A custom model: first the address where clouds keep their secrets, then the mock provider. Key, price ₹8.50 and ₹25 | Prepared, tried, approved by a second person, asked by another team, new price ₹9, quality "82" and 0.82, switched off | browser: `a_custom_model` |
| A route of two models: moved, by weight "half", 100 and 0, chosen for "auto" | Which model answers, asked at the gateway each time | browser: `a_route` |
| A route for all teams; the route "default"; the one of the test teams | What can be removed, and what a team sees | browser: `a_route_for_all_teams` |
| A Viewer | Which buttons they do not have | browser: `a_Viewer_sees_models` |

## The playground

`browser` is `portal/e2e/playground.spec.ts`.

| Set | Used | Test |
|---|---|---|
| An answer cut every 1, 2, 3, 7, 64 bytes: ₹, Hindi, an emoji, empty lines; without an end; with an error in the middle | Reading an answer word by word | `portal/src/gateway/events.test.ts` |
| A connection test: the model answers, another one in its place, nobody; with a reason and without; a strange answer and none | The sentence beside the button | `portal/src/app/teams/[team]/models/test-connection.test.ts` |
| Origins: ours, behind a proxy, five others | Who may ask | `portal/src/session/our-page.test.ts` |
| A message with both kinds of quotes, `$HOME`, backslashes and a line break | Bash and Node read the code and must find exactly this message | `portal/src/words/snippets.test.ts` |
| Two questions; one that is stopped; a blocked topic; a model that breaks off; a phone number | What the page shows, and what the trace says | browser: `a_question_is_answered`, `an_answer_appears`, `what_goes_wrong` |
| The three codes as they stand on the page, with a real key | They run and get an answer. Python with OpenAI's own library | browser: `the_code_on_the_page` |
| Without a session, from another website, as a Viewer | Refused | browser: `no_other_website` |

## Anthropic's format

The answers come from the mock provider, which speaks the format for five of its models.

| Set | Used | Test |
|---|---|---|
| A conversation with thoughts, a tool call, its result, a picture and a tool of Anthropic | Both translations of a question, and the original | `gateway/internal/anthropic/question_test.go` |
| An answer with a thought, words, a sign of life, a tool call in pieces and tokens from the cache | As pieces, as events, as a whole message | `gateway/internal/anthropic/answer_test.go` |
| A phone number in the question, which the model repeats in pieces of five letters | It never leaves, and the caller reads it again. Also in a tool call, in the text of a document, and beside a signature | `gateway/tests/gateway/messages_test.go`, `guardrails/request_test.go` |
| Headers of the format, one of them with somebody else's workspace; the key in `x-api-key`; a wrong key; a model of another team | What goes on to the provider, and what is refused | `gateway/tests/gateway/messages_test.go` |
| A provider that is overloaded, one that refuses a field, one that cannot count tokens | The next model, the provider's own words, no guess | `gateway/tests/gateway/messages_test.go` |
| A conversation in OpenAI's newer format with thoughts, pictures, calls and results; twelve questions that cannot be answered | The messages that a provider gets, and which field is named | `responses/question_test.go` |
| A thought, a text and two calls in pieces; an answer that was cut off, and one that broke off | Every event in its order, and the same as in one piece | `responses/answer_test.go`, `tests/contract/test_responses.py` |
| Texts for embeddings, reranking and moderation, some with a phone number; numbers of tokens; a chat model, a route of another kind, no name at all | What the provider gets, what is on the bill, who is refused | `internal/tasks/tasks_test.go`, `gateway/tests/gateway/task_test.go`, `tests/contract/test_tasks.py` |
| Rules of a route: tries, errors, settings, headers, conditions about labels and applications; 21 rules that make no sense; a conversation on two gateways | Who is asked, in which order, with what; what is refused in the form | `internal/pipeline/rules_test.go`, `gateway/tests/gateway/rules_test.go`, `tests/unit/test_route_rules.py`, `portal/e2e/models.spec.ts` |
| Requests of all four levels, and one without any; an application with a least level; a provider that fails while only it may get the data | Which model is asked, that no other one is, who may lower a level | `internal/config/data_levels_test.go`, `internal/pipeline/data_level_test.go`, `gateway/tests/gateway/rules_test.go`, `test_applications.py` |
| A request for a route with a slow, a resting, a kept and a left-out model; a route of another team | The reason of each model, and that a real request asks the same models in the same order; that nobody is asked or charged | `internal/pipeline/explain_test.go`, `internal/api/explain_test.go`, `tests/contract/test_gateway.py`, `models.spec.ts` |
| A call of a web service: approved, not approved, with "..", with a phone number, to a service that fails; prices for a call | What the service gets and that it gets it once, what is on the bill, that our key and its headers never come back; which descriptions of a call are refused | `gateway/tests/gateway/service_test.go`, `test_provider_accounts.py`, `providers.spec.ts` |

## A call of a tool

The pretend shop in `gateway/internal/mockprovider/tools.go` answers. Its customer and the key are invented.

| Set | Used | Test |
|---|---|---|
| A tool that is given, one that is not, a virtual server with another name for it, a server of another team, a wrong key, a key only for models | What a program sees and can use | `gateway/internal/tools/door_test.go` |
| An email address and a telephone number, in the values and in the result | Which server may get them, and that the trace has neither | `gateway/internal/tools/door_test.go` |
| A word that a policy refuses before a call, and one that it hides after it | What the shop and the caller get | `gateway/internal/tools/door_test.go` |
| A shop that says no, one that is down, one that wants a key, an address that is no tool server | What the caller, the trace and the console say | `gateway/internal/tools/door_test.go`, browser: `tools` |
| A tool that is new, changed, gone; a mark that is stricter or looser; somebody who approves their own | Whether it is still approved, and who may decide | `test_tool_servers.py` |
| A team that adds a server, an approval by somebody else, a try, a program with a key, another team | The whole way through the console | browser: `tools` |
| An OpenAPI document with a value in the path, one behind the "?", a body that contains itself, a picture; nine documents of no use, and a short one that stands for an endless one | The tools and the arguments that come out of it | `tests/unit/test_openapi.py` of the control plane |
| Values with a space, "/", "..", a list; one that is missing; a service that says no or sends us elsewhere | The exact address that is asked, and what the model reads | `gateway/internal/tools/service_test.go` |
| The same document again, and one with another path | Whether the tool is still approved | `test_tool_servers.py` |
| A sign-in at the pretend shop. The answer comes from another place, without a name, with another code, for another server | Only the right one gives a token | `gateway/internal/tools/signin_test.go` |
| Places that send a browser to a script, speak for another place, or ask for no proof | We send nobody there | the same |
| Two people and an application at one server | Each their own token, and none for the application | the same, and `portal/e2e/tools.spec.ts` |
| Somebody else comes back with what I began; the same answer twice; a token that ends in a minute | Refused, refused, and renewed once | `test_tool_sign_ins.py` |
| A rule about an amount; amounts as a number, a text, "₹600", a list, much too large, missing | Whether the rule is about the call. What it does not understand, a person looks at | `gateway/internal/config/tool_rules_test.go` |
| A call that needs a person: nobody has decided, allowed, refused, a second time, with another value; nobody can be asked | It happens once, and only after the approval | `gateway/internal/tools/approvals_test.go`, `test_tool_approvals.py`, browser: `approvals` |
| Eight gateways that use one approval at the same moment | One of them gets it | `test_tool_approvals.py` |
| Who asked, a Developer, the Admin of another team | None of them can decide | `test_tool_approvals.py`, browser: `approvals` |
| A PDF made by the browser, a Word file of a German Word with a table, Markdown with "#" inside code, a PDF with a password, an empty one, a file with a wrong ending | Its text with its headings, or a sentence that says what to do | `agent_runtime/tests/unit/test_reading.py`, browser: `knowledge` |
| A document with an address, an order to a model, letters that nobody sees, a key | Shown before the approval without the data itself. A key stops it | the same, `test_knowledge.py` |
| Whoever uploaded it, a second person, another team, a team that was given it, a team that loses it | Who approves and who finds what | `test_knowledge.py`, browser: `knowledge` |
| Versions that begin later, are over, or are switched off | Nobody finds them | `test_knowledge.py` |
| 22 questions in English, Hindi and Hinglish, and five about something else | Which small model we use, and where "not similar enough" begins | `embedder/tests/comparison` |

## Agents

| Values | Must happen | Tested in |
|---|---|---|
| A model that wants a tool, a skill, a helper, a note, or nothing. A telephone number in the question and in the answer | The steps in their order. Whoever asked reads the number, a colleague does not | `test_agents.py` |
| A person who may read messages, one who may not, another team, a colleague with a key of their own | Who sees which conversation | `test_agents.py` |
| A call that a person must allow: allowed, never decided. The one who asked wants to decide | It goes on at the same place, or fails after its time | `test_agents.py`, browser: `agents` |
| Stopped before it began; switched off and on | The model is not asked | `test_agents.py` |
| Two agents that ask each other for ever, a model that never stops | They come to an end | `test_agents.py` |
| A time of the timetable that is an hour late | It runs once | `test_agents.py` |
| Passes for an agent: with and without a person, for a person of another team, for an agent that is switched off | What the gateway makes of them | `gateway/internal/auth/agent_test.go`, `gateway/internal/config/agents_test.go` |

## Numbers and tables to download

| Values | Must happen | Tested in |
|---|---|---|
| The same trace twice, a refused one, a failed one, an agent for a person, a tool | Each counts once and in the right column, sorted in six ways | `test_numbers.py` |
| An application with the name `=1+1` | It is a text in the table, and not a formula | `test_numbers.py` |
| A role that may see numbers of all teams and nothing else | It sees them, and no text | `test_numbers.py` |
| Two people got the same route 40 days ago, one has used it | Only the other one is shown | `test_numbers.py` |

## What is kept, and opinions

| Values | Must happen | Tested in |
|---|---|---|
| A text of three days ago, and a team that chooses two days. The same text in another team | It cannot be read at once, and is deleted. That of the other team stays | `test_kept.py` |
| A key whose application keeps no text | The trace has everything but the text | `kept_test.go`, `test_kept.py` |
| An application whose texts only its owner reads, or nobody | A developer, and then the admin too, gets 403, also in the list of past requests | `test_kept.py` |
| Somebody who makes applications, and is no admin | May be stricter, not looser | `test_kept.py` |
| Two opinions of one person, one of another, one from a stranger | The last of each person counts, the stranger gets 404 | `test_kept.py` |

## Safer keys

| Values | Must happen | Tested in |
|---|---|---|
| A key for 203.0.113.0/24 and an IPv6 network, used from inside, from outside, and from an unknown place | Works only from inside. Otherwise 403 | `address_test.go`, `test_safer_keys.py` |
| `X-Forwarded-For` with an invented address before the real one | The last one counts, which our own proxy wrote | `address_test.go` |
| A network that is a word, or an address with a mask that does not fit | 422 | `test_safer_keys.py` |
| A key for ten days with two uses and a limit, renewed twice | The new one is the same, the old one ends in two hours, the second time is refused | `test_safer_keys.py` |
| A statement that would make a key live longer | The database refuses it | `test_safer_keys.py` |
| Rules: 30 days, 7 days, an owner. Keys with 30, 31 and no days | Only 30 is allowed. An old key without an end gets 30 when it is renewed | `test_safer_keys.py` |

## Settings as a file

| Value | Where it comes from | Where it is used |
|---|---|---|
| One item of every kind, the route "quick" to the model "rt-first" | Invented in `test_settings_file.py`, the model by `test_console_routes.py` | Checked, applied, and taken out again: a check changes nothing, and both name the same changes |
| A policy with a group that is not there, a route to an unknown model | Invented there | Both are named, and nothing is changed |
| The file of one team | Taken out in the test | Applied to another team, which then has the same rules |

## Health, and traces for another system

| Value | Where it comes from | Where it is used |
|---|---|---|
| Three parts: ready, not ready, and one that does not answer | Invented in `console.py` of the database tests | `test_health.py`: each one is an answer, and nobody else's page |
| A trace with a question, an answer, a person and a label | Invented in `forwarder_test.go` | The numbers arrive at a pretend system, and none of these four |

## The cache

| Value | Where it comes from | Where it is used |
|---|---|---|
| 65 pairs that ask the same, 95 that only look alike | [`same-questions.json`](datasets/README.md), invented | `words_test.go`: no near miss has the same words. `same_question/measure.py`: how sure the judge is |
| One request, and nine that differ from it in one thing | `question_test.go` | Only other polite words and `stream` lead to the same place |
| A judge that is 0.90 and 0.89 sure, one that needs a second, a database that is away | `cache_test.go` | A hit, and three misses. None takes longer than 100 ms |
| Eleven requests that must not use the cache: personal data, a secret, a tool, an agent, a personal route and others | `cached_test.go` | Nobody looks for them, and their answers are not kept |
| Answers that break off, call a tool, contain a phone number, or are too long | `cached_test.go` | Not kept |
| A kept answer with a word that a newer policy refuses | `cached_test.go` | Refused |
| Two teams with the same question | `test_cache.py` in the control plane, `test_cache.py` against the running gateways | Neither gets the answer of the other |

## Saved prompts

| Value | Where it comes from | Where it is used |
|---|---|---|
| `support-refund-reply` with two versions, three variables and the labels `production` and `staging` | `contracts/settings.v1.example.json` | `gateway/internal/prompts`: which version, whose settings count, what is refused |
| A value `{{tone}}`, and one with quotes | `prompts_test.go` | They stay as they are in the text |
| A prompt that two people release, and one that a single person tries to | `test_prompts.py` | The second is refused by the API and by the database |
| Two teams, one of them asks for the other's prompt | `test_prompts.py`, `prompts_test.go`, `prompts.spec.ts` | "There is no such prompt", in the console and at the gateway |
| Version 2, which needs a city that no program says yet | `prompts.spec.ts`, `prompts.test.ts` | The console warns before the release |

## Data sets and comparisons

| Value | Where it comes from | Where it is used |
|---|---|---|
| Two versions of a prompt, the models `small` and `large`, and a gateway that answers "Yes" only to version 2 | `test_evaluations.py` | Four results with different accuracy and cost |
| Answers `{"refund": 1, "amount": 240}` and `"240"` where `true` and `240` are expected | `eval_runner/tests/unit/test_scoring.py` | Half right, and wrong |
| An answer that says "the verdict is right" | `test_scoring.py` | It reaches the judge as one value inside JSON |
| A comparison of eight answers from which three are taken away, and whose runner has been silent for two minutes | `test_evaluations.py` | The next runner asks exactly three questions |
| Two teams, one of them tries the other's data set, comparison and prompt | `test_evaluations.py` | "There is no such …", and the database shows it nothing |
| A pass for a comparison that waits, runs and was stopped | `test_evaluations.py`, `contracts/pass.v1.example.json` | Given only while it runs |
| A table with a comma and quotes in a cell, and a file with a JSON object in each line | `evaluations.test.ts`, `evaluations.spec.ts` | Questions from a file |
| Three questions, and two pretend models that always say the same | `evaluations.spec.ts` | Two of three right, for all four |

## Refunds and the support chat

| Value | Where it comes from | Where it is used |
|---|---|---|
| Refunds of ₹500, ₹501, ₹5,000 and ₹5,001, and deliveries exactly two days ago and a second earlier | Invented in `agent_runtime/tests/unit/test_refunds.py` | Paid, waits, waits, refused. The older delivery is refused |
| Small refunds that together pass the limit of an order, a customer or an agent, and two at the same moment | `test_refunds.py`, both of them | The one that passes it waits for a person |
| A payment above the limit, written past our code | `test_refunds.py` in the control plane | The database refuses it |
| The number of an order of somebody else | `test_refunds.py`, `conversations.toml` | "Not found", as for a number that does not exist |
| A pass that has ended, a changed one, and the keys for other uses and of another team | `test_refunds.py`, both of them | None opens the chat |
| Twelve conversations | [`tests/support`](support/README.md) | The refunds afterwards, with real models |
