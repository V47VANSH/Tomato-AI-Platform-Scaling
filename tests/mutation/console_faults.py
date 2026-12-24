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
        "yield Visit(connection, person, Access(team_id, frozenset()))",
        "yield Visit(connection, person, Access(team_id, platform.permissions))",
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
        "if teams := await rows.list_teams_with_no_other_admin(connection, person_id):",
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
        """    message = f"{field}: {first['msg']}" if field else str(first["msg"])""",
        """    message = f"{field}: {first['msg']} {first['input']}" if field else str(first["msg"])""",
    ),
    Fault(
        "every refusal of the database is called a conflict",
        PROBLEMS,
        'if getattr(error.orig, "sqlstate", None) == LAST_ADMIN:',
        "if True:",
    ),
    # The first admin
    Fault(
        "whoever signs in becomes the first admin",
        ACCOUNTS,
        "if found is None and who.email == self._first_admin_email and await",
        "if found is None and await",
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
        "if theirs and set(theirs.permissions or []) - access.permissions:",
        "if False:",
    ),
    Fault(
        "an admin disables their own account",
        ACCOUNTS,
        "if actor.id == str(person_id):",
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
        "await rows.set_password_needed(connection, person_id, is_needed=True)",
        "await rows.set_password_needed(connection, person_id, is_needed=False)",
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
]
