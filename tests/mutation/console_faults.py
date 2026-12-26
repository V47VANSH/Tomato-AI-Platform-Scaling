"""Mistakes that somebody could make behind the console: who gets in, with which rights, and what is saved.

A tool could break these files too, but each break needs a test with a real database. So here are only the mistakes that
would hurt, written by hand. When you add a rule to the console's API, add here what it would look like broken.
"""

from sql_faults import Fault

DOOR = "api/person_access.py"
PROBLEMS = "api/problems.py"
PEOPLE = "repositories/people.py"
ACCOUNTS = "services/accounts.py"
AUDIT = "repositories/audit.py"
MEMBERS = "services/members.py"
MEMBER_ROWS = "repositories/members.py"
ROLES = "services/roles.py"
ROLE_ROWS = "repositories/roles.py"
KEYS = "services/keys.py"
KEY_ROWS = "repositories/keys.py"
KEY_FORMS = "api/keys.py"
POLICIES = "services/policies.py"
POLICY_ROWS = "repositories/policies.py"
ROUTES = "services/routes.py"
ROUTE_ROWS = "repositories/routes.py"
TEAMS = "services/platform_teams.py"
TEAM_ROWS = "repositories/teams.py"
FRAME = "api/teams.py"
REQUESTS = "services/change_requests.py"
REQUEST_PAGES = "api/change_requests.py"
REQUEST_ROWS = "repositories/change_requests.py"
PROVIDERS = "services/provider_accounts.py"
OUTSIDE = "services/outside.py"
PROVIDER_ROWS = "repositories/provider_accounts.py"
PROVIDER_PAGES = "api/provider_accounts.py"
SNAPSHOT = "repositories/snapshot.py"
PASSES = "api/passes.py"
GATEWAY_SETTINGS = "services/gateway_settings.py"
LOG_ROWS = "repositories/audit_log.py"
WATCH = "services/audit_watch.py"
SUMS = "repositories/reports.py"
TRACE_ROWS = "repositories/traces.py"
REPORTS = "services/reports.py"
REPORT_PAGES = "api/reports.py"

FAULTS = [
    # The door
    Fault(
        "every member may do everything",
        DOOR,
        "if own and (self.permission is None or own.allows(self.permission)):",
        "if own:",
    ),
    Fault(
        "a team that is not yours answers differently from one that does not exist",
        DOOR,
        """        if own is None:
            raise NotFound("There is no such team, or you do not belong to it.")""",
        """        if own is None:
            raise NotFound(f"You do not belong to team {team_id}.")""",
    ),
    Fault(
        "everybody in the Platform team may look, whatever their role",
        DOOR,
        "if platform and platform.allows(self.platform) and await rows.is_team(connection, team_id):",
        "if platform and await rows.is_team(connection, team_id):",
    ),
    Fault(
        "the platform may look at a team that does not exist",
        DOOR,
        "platform.allows(self.platform) and await rows.is_team(connection, team_id):",
        "platform.allows(self.platform):",
    ),
    Fault(
        "a visitor from the platform brings the rights of the Platform team",
        DOOR,
        "only_looking = Access(team_id, frozenset())",
        "only_looking = Access(team_id, platform.permissions)",
    ),
    Fault(
        "a team's request uses the database user that sees all teams",
        DOOR,
        "async with self._open(self._database.team, person, team_id) as connection:",
        "async with self._open(self._database.platform, person, team_id) as connection:",
    ),
    Fault(
        "a platform page checks no right",
        DOOR,
        """            access.check(self.permission)
            yield""",
        "            yield",
    ),
    Fault(
        "a disabled account still opens pages",
        DOOR,
        "if standing.is_disabled:",
        "if False:",
    ),
    Fault(
        "a temporary password opens everything",
        DOOR,
        "if standing.must_change_password:",
        "if False:",
    ),
    Fault(
        '"done" leaves before it is saved',
        DOOR,
        'return params.Depends(TeamRule(self._database, self._login, permission, platform), scope="function")',
        "return params.Depends(TeamRule(self._database, self._login, permission, platform))",
    ),
    Fault(
        "an address without a rule starts",
        DOOR,
        "        if address.rule is None:",
        "        if False:",
    ),
    Fault(
        "a check that finds no address is content",
        DOOR,
        "    if not addresses:",
        "    if False:",
    ),
    # What the door knows
    Fault(
        "a disabled team still opens",
        PEOPLE,
        "LEFT JOIN control.teams ON teams.id = :team_id AND teams.status = 'active'",
        "LEFT JOIN control.teams ON teams.id = :team_id",
    ),
    Fault(
        "a disabled team is still offered",
        PEOPLE,
        "WHERE teams.status = 'active'\nORDER BY teams.is_platform, teams.name",
        "ORDER BY teams.is_platform, teams.name",
    ),
    Fault(
        "the last admin is refused only by the database, without the name of the team",
        ACCOUNTS,
        "if teams := await rows.list_teams_with_no_other_admin(visit.connection, person_id):",
        "if teams := []:",
    ),
    Fault(
        "a disabled colleague counts as another admin",
        PEOPLE,
        "  JOIN control.users ON users.id = others.user_id AND users.disabled_at IS NULL\n",
        "  JOIN control.users ON users.id = others.user_id\n",
    ),
    # Refusals
    Fault(
        "a refused password is repeated in the answer",
        PROBLEMS,
        'message = f"{field}: {reason}" if field',
        """message = f"{field}: {reason} {first['input']}" if field""",
    ),
    Fault(
        "somebody who has mistyped an address has to read a pattern",
        PROBLEMS,
        'if first["type"] == "string_pattern_mismatch"',
        "if False",
    ),
    Fault(
        "every refusal of the database is called a conflict",
        PROBLEMS,
        "if code == LAST_ADMIN:",
        "if True:",
    ),
    Fault(
        "whoever is slower by a moment hears of our own mistake",
        PROBLEMS,
        'NAME_IS_TAKEN = "23505"',
        'NAME_IS_TAKEN = ""',
    ),
    # Our own checks come before the rules of the database, which cannot say what to do.
    Fault(
        "the name of another team is refused only by the database",
        TEAMS,
        "if await rows.is_slug_taken(visit.connection, slug):",
        "if False:",
    ),
    Fault(
        "the name of another role is refused only by the database",
        ROLES,
        "if await rows.is_name_taken(visit.connection, owner, name, except_for):",
        "if False:",
    ),
    Fault(
        "the name of another route is refused only by the database",
        ROUTES,
        "if await rows.is_name_taken(visit.connection, owner, wish.name, except_for):",
        "if False:",
    ),
    Fault(
        "the name of another provider is refused only by the database",
        PROVIDERS,
        "if await rows.is_name_taken(visit.connection, name):",
        "if False:",
    ),
    Fault(
        "a second wish for the same thing is refused only by the database",
        REQUEST_ROWS,
        "ON CONFLICT (team_id, kind, subject) WHERE status = 'waiting' DO NOTHING\n",
        "",
    ),
    Fault(
        "somebody who belongs to the team already is refused only by the database",
        MEMBER_ROWS,
        "ON CONFLICT DO NOTHING\n",
        "",
    ),
    Fault(
        "whoever chooses what is just being removed hears of our own mistake",
        PROBLEMS,
        'IS_IN_USE = "23503"',
        'IS_IN_USE = ""',
    ),
    Fault(
        "a text that cannot be stored looks like our own mistake",
        PROBLEMS,
        "if code in LETTER_ZERO:",
        "if False:",
    ),
    # The first admin
    Fault(
        "whoever signs in becomes the first admin",
        ACCOUNTS,
        "if account is None and who.email == self._first_admin_email:",
        "if account is None:",
    ),
    Fault(
        "whatever the first admin's page asks while they get their account is refused",
        ACCOUNTS,
        "            if await rows.has_platform_admin(connection):\n                return\n",
        '            if await rows.has_platform_admin(connection):\n                raise NoAccount("too late")\n',
    ),
    Fault(
        "a second first admin",
        ACCOUNTS,
        "if await rows.has_platform_admin(connection):",
        "if False:",
    ),
    Fault(
        "a disabled admin counts as one, and nobody gets back in",
        PEOPLE,
        "  JOIN control.users ON users.id = members.user_id AND users.disabled_at IS NULL\n",
        "",
    ),
    Fault(
        "a first admin although strangers can sign up",
        ACCOUNTS,
        "if not await self._login_service.is_sign_up_closed():",
        "if False:",
    ),
    # Accounts
    Fault(
        "whoever may do less replaces an admin's password",
        ACCOUNTS,
        "if theirs and set(theirs.permissions or []) - visit.access.permissions:",
        "if False:",
    ),
    Fault(
        "an admin disables their own account",
        ACCOUNTS,
        "if person_id == visit.person.id:",
        "if False:",
    ),
    Fault(
        "a new account keeps the password that the admin knows",
        ACCOUNTS,
        "await rows.add_account(connection, person_id, email, name, must_change_password=True)",
        "await rows.add_account(connection, person_id, email, name, must_change_password=False)",
    ),
    Fault(
        "a replaced password stays the one that the admin knows",
        ACCOUNTS,
        "await rows.note_new_password(visit.connection, person_id, is_temporary=True, kept_session=None)",
        "await rows.note_new_password(visit.connection, person_id, is_temporary=False, kept_session=None)",
    ),
    Fault(
        "an account that exists already gets a new password",
        ACCOUNTS,
        "if await rows.find_account(connection, email) is not None:",
        "if False:",
    ),
    Fault(
        "the log does not say which request it was",
        AUDIT,
        '"request_id": current_trace_id.get(),',
        '"request_id": None,',
    ),
    # People and roles of a team
    Fault(
        "somebody gives a role that allows more than they may do",
        MEMBERS,
        "    visit.access.check_may_give(role.permissions)\n",
        "",
    ),
    Fault(
        "somebody changes the role of a person who may do more",
        MEMBERS,
        """    old = await find_role_of(visit, person_id)
    visit.access.check_may_change(old.permissions)
""",
        """    old = await find_role_of(visit, person_id)
""",
    ),
    Fault(
        "somebody removes a person who may do more",
        MEMBERS,
        """    role = await find_role_of(visit, person_id)
    visit.access.check_may_change(role.permissions)
""",
        """    role = await find_role_of(visit, person_id)
""",
    ),
    Fault(
        "the shared roles can be given in the Platform team",
        ROLE_ROWS,
        "(roles.team_id IS NULL AND :team_id <> control.platform_team())",
        "(roles.team_id IS NULL AND :team_id IS NOT NULL)",
    ),
    Fault(
        "a new role gets rights that its maker does not have",
        ROLES,
        """    check_fits(owner, permissions)
    visit.access.check_may_give(permissions)
    await check_name(visit, owner, name)
""",
        """    check_fits(owner, permissions)
    await check_name(visit, owner, name)
""",
    ),
    Fault(
        "a changed role gets rights that nobody here has",
        ROLES,
        """    visit.access.check_may_change(had)
    visit.access.check_may_give(permissions)
""",
        """    visit.access.check_may_change(had)
""",
    ),
    Fault(
        "somebody takes rights away that they do not have",
        ROLES,
        """    visit.access.check_may_change(had)
    visit.access.check_may_give(permissions)
""",
        """    visit.access.check_may_give(permissions)
""",
    ),
    Fault(
        "somebody removes a role that may do more",
        ROLES,
        "    visit.access.check_may_change(role.permissions)\n",
        "",
    ),
    Fault(
        "a role for all teams may run the platform",
        ROLES,
        "if owner is None and any(permission.is_platform for permission in permissions):",
        "if False:",
    ),
    Fault(
        "a team's role may be called like a default one",
        ROLE_ROWS,
        "    AND ({BELONGS_TO} OR is_default)",
        "    AND {BELONGS_TO}",
    ),
    Fault(
        "a changed role keeps the rights that were taken away",
        ROLES,
        "await rows.remove_permissions(visit.connection, role_id, had - permissions)",
        "await rows.remove_permissions(visit.connection, role_id, permissions - had - permissions)",
    ),
    # Keys
    Fault(
        "a key gets a role that allows more than its maker may do",
        KEY_FORMS,
        "role = await find_role_to_give(visit, form.role_id)",
        "role = await read_role(visit.connection, form.role_id)",
    ),
    Fault(
        "a person revokes the key of a colleague",
        KEYS,
        "if only_own and key.owner_id != visit.person.id:",
        "if False:",
    ),
    Fault(
        "the audit log keeps the hash of a key",
        KEYS,
        """        "prefix": key.prefix,
    }""",
        """        "prefix": key.secret,
    }""",
    ),
    Fault(
        "the list says that a key works although its owner has left",
        KEY_ROWS,
        "(members.user_id IS NOT NULL AND owners.disabled_at IS NULL)",
        "(owners.disabled_at IS NULL)",
    ),
    Fault(
        "a person's own key has no small limit",
        KEY_FORMS,
        "            rpm_limit=PER_MINUTE_OF_A_PERSON,\n",
        "",
    ),
    # Budgets and guardrails
    Fault(
        "a budget goes past its cap",
        POLICIES,
        "if cap is not None and (micro_inr is None or micro_inr > cap):",
        "if cap is not None and micro_inr is None:",
    ),
    Fault(
        "a budget with a cap may be exactly one below it",
        POLICIES,
        "micro_inr > cap):",
        "micro_inr >= cap):",
    ),
    Fault(
        "a budget only in tokens escapes the cap in rupees",
        POLICIES,
        "(micro_inr is None or micro_inr > cap)",
        "(micro_inr is not None and micro_inr > cap)",
    ),
    Fault(
        "the days of the budgets are not those of India",
        POLICY_ROWS,
        "('month', date_trunc('month', now(), 'Asia/Kolkata'))",
        "('month', date_trunc('month', now(), 'America/Los_Angeles'))",
    ),
    Fault(
        "what other teams spent counts as well",
        POLICY_ROWS,
        "LEFT JOIN billing.usage_hour AS usage ON usage.team_id = :team_id AND usage.hour >= begins.at",
        "LEFT JOIN billing.usage_hour AS usage ON usage.hour >= begins.at",
    ),
    Fault(
        "the platform raises a cap alone",
        TEAMS,
        "if old.cap_micro_inr is not None and cap_micro_inr > old.cap_micro_inr:",
        "if False:",
    ),
    Fault(
        "a lower cap leaves the budget above it",
        POLICY_ROWS,
        "SET limit_micro_inr = least(budgets.limit_micro_inr, excluded.ceiling_micro_inr),\n  ceiling",
        "SET ceiling",
    ),
    # The Platform team looks into a team. Its database user sees all teams, so only our filter keeps them apart
    Fault(
        "the platform sees the keys of all teams together",
        KEY_ROWS,
        "WHERE keys.team_id = :team_id\nORDER BY",
        "WHERE keys.team_id = :team_id OR true\nORDER BY",
    ),
    Fault(
        "the platform sees the people of all teams together",
        MEMBER_ROWS,
        "WHERE members.team_id = :team_id\nORDER BY",
        "WHERE members.team_id = :team_id OR true\nORDER BY",
    ),
    Fault(
        "the platform sees the routes of all teams together",
        ROUTE_ROWS,
        "WHERE routes.id IN (SELECT control.known_things(:team_id)) GROUP BY",
        "GROUP BY",
    ),
    Fault(
        "the platform sees the roles of all teams together",
        ROLE_ROWS,
        'FITS_THE_TEAM = "(roles.team_id = :team_id OR',
        'FITS_THE_TEAM = "(roles.team_id = :team_id OR true OR',
    ),
    # Routes
    Fault(
        "a real team puts the mock provider into its route",
        ROUTE_ROWS,
        "    AND providers.is_test = (SELECT is_eval FROM control.teams WHERE id = :team_id)\n",
        "",
    ),
    Fault(
        "a test team chooses a route that costs money",
        ROUTE_ROWS,
        "WHERE found.team_id = :team_id OR things.is_test = teams.is_eval OR found.id = teams.default_route_id\n",
        "",
    ),
    Fault(
        "a model that is switched off can be put into a route",
        ROUTE_ROWS,
        "WHERE models.enabled AND providers.enabled\n",
        "WHERE providers.enabled\n",
    ),
    Fault(
        "a price of next year is shown as today's",
        ROUTE_ROWS,
        "ON prices.model_id = models.id AND prices.effective_from <= now()",
        "ON prices.model_id = models.id",
    ),
    Fault(
        "a team changes a route that all teams share",
        ROUTES,
        "if await rows.lock_route(visit.connection, owner, route_id):",
        "if True:",
    ),
    Fault(
        "a route is called like a model",
        ROUTES,
        "if await rows.is_model(visit.connection, wish.name):",
        "if False:",
    ),
    Fault(
        "the route that everybody falls back to can be removed",
        ROUTES,
        "if owner is None and route.name == FALLBACK:",
        "if False:",
    ),
    Fault(
        "the route that everybody falls back to gets another name",
        ROUTES,
        "if owner is None and old.name == FALLBACK and wish.name != FALLBACK:",
        "if False:",
    ),
    Fault("a team takes any route as its default", ROUTES, "if route_id is not None and chosen is None:", "if False:"),
    # The Platform team
    Fault(
        "a helper of the platform makes themselves its admin",
        TEAMS,
        "if team_id == people.PLATFORM_TEAM:\n        visit.access.check_may_give(admin.permissions)\n",
        "if False:\n        pass\n",
    ),
    Fault(
        "the Platform team disables itself",
        TEAMS,
        "if is_disabled and team_id == people.PLATFORM_TEAM:",
        "if False:",
    ),
    Fault(
        "nobody is told about an admin from the platform",
        FRAME,
        "is_told = visit.access.allows(Permission.MEMBERS_MANAGE)",
        "is_told = False",
    ),
    Fault(
        "an account that is disabled becomes an admin",
        TEAMS,
        "if not await people.can_sign_in(visit.connection, person_id):",
        "if False:",
    ),
    Fault(
        "test teams hide the real ones",
        TEAM_ROWS,
        "WHERE teams.is_eval = :are_test_teams",
        "WHERE (teams.is_eval = :are_test_teams OR true)",
    ),
    Fault(
        "nobody can say what a model was before",
        PROVIDERS,
        'await visit.record("model.changed", "models", model_id, before=before, after=after)',
        'await visit.record("model.changed", "models", model_id, after=after)',
    ),
    # What needs a second person
    Fault(
        "a refusal does not say why",
        REQUESTS,
        "if not is_approved and not reason:",
        "if False:",
    ),
    Fault(
        "somebody approves a step that they did not see",
        REQUESTS,
        "if budget.cap_micro_inr != wish.from_micro_inr:",
        "if False:",
    ),
    Fault(
        "a refusal raises the cap as well",
        REQUESTS,
        "    if is_approved:\n        await raise_cap",
        "    if True:\n        await raise_cap",
    ),
    Fault(
        "an approval changes nothing",
        REQUESTS,
        "    if is_approved:\n        await raise_cap",
        "    if False:\n        await raise_cap",
    ),
    Fault(
        "one's own wish is a decision that somebody else made already",
        REQUESTS,
        "if request.requested_by == visit.person.id:",
        "if False:",
    ),
    Fault(
        "a colleague can withdraw a wish",
        REQUESTS,
        "if request.requested_by != visit.person.id:",
        "if False:",
    ),
    Fault(
        "a wish for the same cap",
        REQUESTS,
        "if cap_micro_inr <= cap:",
        "if cap_micro_inr < cap:",
    ),
    Fault(
        "everybody in the team may ask for a bigger cap",
        REQUEST_PAGES,
        "rules.may(Permission.BUDGETS_EDIT)",
        "rules.may_belong",
    ),
    Fault(
        "whoever may look at the platform may decide",
        REQUEST_PAGES,
        "access.on_platform(Permission.PLATFORM_BUDGET_CAPS_APPROVE)",
        "access.on_platform(Permission.PLATFORM_SETTINGS_READ)",
    ),
    # The audit log
    Fault(
        "the platform sees the log of all teams together",
        LOG_ROWS,
        'OF_TEAM = "log.team_id = :team_id"',
        'OF_TEAM = "(log.team_id = :team_id OR true)"',
    ),
    Fault(
        "the platform's own log contains that of the teams",
        LOG_ROWS,
        'OF_PLATFORM = "log.team_id IS NULL"',
        'OF_PLATFORM = "true"',
    ),
    Fault(
        "an entry is on two pages",
        LOG_ROWS,
        "OR log.id < cast(:older_than AS bigint)",
        "OR log.id <= cast(:older_than AS bigint)",
    ),
    Fault(
        "a page that is just full promises another one",
        LOG_ROWS,
        "has_more=len(found) > limit",
        "has_more=len(found) >= limit",
    ),
    Fault(
        "an entry with another hash still counts as the one we knew",
        LOG_ROWS,
        "ON log.id = known.id AND log.row_hash = known.row_hash",
        "ON log.id = known.id",
    ),
    Fault(
        "the watch forgets what it saw",
        WATCH,
        "        self._known = newest",
        "        self._known = []",
    ),
    # Reports
    Fault(
        "the platform sees the requests of all teams added up as one team's",
        SUMS,
        "AND {{time}} < :end AND team_id = ANY(:teams)",
        "AND {{time}} < :end AND (team_id = ANY(:teams) OR true)",
    ),
    Fault(
        "the platform sees the money of all teams added up as one team's",
        SUMS,
        "AND {{time}} < :end AND usage.team_id = ANY(:teams)",
        "AND {{time}} < :end AND (usage.team_id = ANY(:teams) OR true)",
    ),
    Fault(
        "money for a model that is gone is left out",
        SUMS,
        "AS usage LEFT JOIN control.models",
        "AS usage JOIN control.models",
    ),
    Fault(
        "a week shows what is older too",
        SUMS,
        "WHERE {{time}} >= :begin AND {{time}} < :end AND team_id",
        "WHERE {{time}} >= :begin - interval '20 days' AND {{time}} < :end AND team_id",
    ),
    Fault(
        "p95 is p50",
        SUMS,
        "telemetry.percentile({LATENCY_COUNTS}, 0.95) AS p95_ms",
        "telemetry.percentile({LATENCY_COUNTS}, 0.5) AS p95_ms",
    ),
    Fault(
        "the longest waiting times are left out",
        SUMS,
        "RANGES = 27",
        "RANGES = 22",
    ),
    Fault(
        "a request can be opened under any team",
        TRACE_ROWS,
        "FROM telemetry.traces WHERE request_id = :request_id AND team_id = :team_id",
        "FROM telemetry.traces WHERE request_id = :request_id AND (team_id = :team_id OR true)",
    ),
    Fault(
        "the list of a team shows the requests of all",
        TRACE_ROWS,
        "WHERE traces.team_id = chosen.team_id AND",
        "WHERE (traces.team_id = chosen.team_id OR true) AND",
    ),
    Fault(
        "a request is on two pages",
        TRACE_ROWS,
        "(started_at, request_id) < (:older_time, :older_id)",
        "(started_at, request_id) <= (:older_time, :older_id)",
    ),
    Fault(
        "requests of the same moment are left out",
        TRACE_ROWS,
        "(started_at, request_id) < (:older_time, :older_id)",
        "started_at < :older_time AND :older_id IS NOT NULL",
    ),
    Fault(
        "a page of requests that is just full promises another one",
        TRACE_ROWS,
        "len(found) > limit",
        "len(found) >= limit",
    ),
    Fault(
        "a caller's mistake is in the list of our errors",
        TRACE_ROWS,
        "error_code IS NOT NULL AND status_code NOT BETWEEN 400 AND 499",
        "error_code IS NOT NULL",
    ),
    Fault(
        "nobody learns who read a text",
        REPORTS,
        '    await visit.record("message.read", "traces", request_id)\n',
        "",
    ),
    Fault(
        "without the traces nobody sees the money",
        REPORTS,
        "        traffic = None  # what was spent is still worth showing",
        "        raise",
    ),
    Fault(
        "whoever may see usage may read the text",
        REPORT_PAGES,
        "rules.may(Permission.MESSAGES_READ)",
        "rules.may_see_usage",
    ),
    Fault(
        "test teams are in the reports",
        REPORT_PAGES,
        "names = await read_names(visit.connection, are_test_teams=are_test_teams)\n"
        "        return await reports.show_overview",
        "names = await read_names(visit.connection, are_test_teams=True)\n        return await reports.show_overview",
    ),
    # Custom models
    Fault("what was approved becomes something else", PROVIDERS, "    if account.is_approved:\n", "    if False:\n"),
    Fault(
        "it changes while somebody decides about it",
        PROVIDERS,
        """    if account.is_waiting:
        raise Conflict("Somebody is asked to approve it as it is. Withdraw that request first.")
    return account""",
        "    return account",
    ),
    Fault(
        "our key goes to a new address",
        PROVIDERS,
        "wish.base_url != old.base_url and (keeps_key or keeps_headers)",
        "False",
    ),
    Fault(
        "a new key is sealed for the old address",
        PROVIDERS,
        "await self._store(visit, account_id, secrets, wish.base_url)",
        "await self._store(visit, account_id, secrets, old.base_url)",
    ),
    Fault(
        "a key is stored as somebody typed it in",
        OUTSIDE,
        "return seal_credential(self._sealing_key, credential, address) if credential else None",
        "return credential or None",
    ),
    Fault(
        "nobody looks where a name leads",
        OUTSIDE,
        "        check_found(found, allows_private=self._allows_private)\n",
        "        del found\n",
    ),
    Fault("a new price is forgotten", PROVIDERS, "    await rows.add_price(visit.connection, model_id, price)\n", ""),
    Fault(
        "somebody refuses or approves what they prepared",
        PROVIDERS,
        "if await rows.has_prepared(visit.connection, account_id, visit.person.id):",
        "if False:",
    ),
    Fault("what is approved can be asked for again", PROVIDERS, "    if not models:\n", "    if False:\n"),
    Fault(
        "a refused model can still be tried",
        PROVIDER_ROWS,
        'REFUSE = "UPDATE control.providers SET enabled = false',
        'REFUSE = "UPDATE control.providers SET enabled = true',
    ),
    Fault(
        "a repaired model stays switched off",
        PROVIDER_ROWS,
        "data_level = :data_level, prepared_by = :person_id, enabled = true",
        "data_level = :data_level, prepared_by = :person_id",
    ),
    Fault(
        "whoever repairs it is not its author",
        PROVIDER_ROWS,
        "data_level = :data_level, prepared_by = :person_id, enabled = true",
        "data_level = :data_level, enabled = true",
    ),
    Fault(
        "a built-in provider can be changed like a custom one",
        PROVIDER_ROWS,
        "FROM control.providers WHERE id = :account_id AND team_id = :team_id FOR UPDATE",
        "FROM control.providers WHERE id = :account_id FOR UPDATE",
    ),
    Fault(
        "whoever may look can prepare a model",
        PROVIDER_PAGES,
        "may_prepare = rules.may(Permission.ACCOUNTS_PREPARE)",
        "may_prepare = rules.may_belong",
    ),
    Fault(
        "whoever prepares a model can replace its key after the approval",
        PROVIDER_PAGES,
        "may_manage = rules.may(Permission.ACCOUNTS_MANAGE)",
        "may_manage = may_prepare",
    ),
    Fault(
        "whoever decides about caps opens an endpoint",
        REQUEST_PAGES,
        "access.on_platform(Permission.PLATFORM_ENDPOINTS_APPROVE)",
        "access.on_platform(Permission.PLATFORM_BUDGET_CAPS_APPROVE)",
    ),
    Fault(
        "a decision about a cap works for an endpoint too",
        REQUESTS,
        "if request is None or not isinstance(request.proposal, BiggerCap):",
        "if request is None:",
    ),
    Fault(
        "a decision about an endpoint works for a cap too",
        REQUESTS,
        "if request is None or not isinstance(request.proposal, NewEndpoint):",
        "if request is None:",
    ),
    Fault(
        "what concerns all teams is in the log of one",
        PROVIDERS,
        "after=after, team=team_id)\n\n\nasync def set_data_level",
        "after=after)\n\n\nasync def set_data_level",
    ),
    Fault(
        "the gateways open a custom model before anybody approved it",
        SNAPSHOT,
        "WHERE enabled AND (is_approved OR team_id = control.platform_team())",
        "WHERE enabled",
    ),
    Fault(
        "the gateways treat a custom model like a built-in one",
        SNAPSHOT,
        "data_level, is_test, is_custom\nFROM control.providers",
        "data_level, is_test, false AS is_custom\nFROM control.providers",
    ),
    Fault(
        "a route of all teams contains what nobody approved",
        ROUTES,
        "if model.has_team and (model.is_approved or owner is not None)",
        "if model.has_team",
    ),
    # Passes for the playground
    Fault(
        "whoever may look can spend the team's money",
        PASSES,
        "rules.may(Permission.DEVELOPMENT_KEYS_CREATE)",
        "rules.may_look",
    ),
    Fault(
        "somebody who left keeps the playground",
        SNAPSHOT,
        "WHERE people.disabled_at IS NULL\nORDER BY members.team_id",
        "ORDER BY members.team_id",
    ),
    Fault(
        "the people of a disabled team are still told to the gateways, which refuse all settings then",
        SNAPSHOT,
        "FROM control.team_members AS members\nJOIN usable_teams ON usable_teams.id = members.team_id",
        "FROM control.team_members AS members",
    ),
    Fault(
        "gateways do not notice another signing key",
        GATEWAY_SETTINGS,
        "return uuid5(version, ",
        "return version or uuid5(version, ",
    ),
]
