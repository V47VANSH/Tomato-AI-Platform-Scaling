# Database tests

They need Docker. Each run starts its own empty Postgres in memory, and a Redis for the few tests that need one, of the versions in `compose.yaml`, and removes them at the end. Your local data is
not touched.

| File | Proves that |
|---|---|
| `test_team_isolation.py` | A team sees and changes only its own, even when our code forgets to filter |
| `test_rights.py` | A team keeps an admin, a revoked key stays revoked, and nobody changes the default roles |
| `test_audit_log.py` | The audit log can only grow, and every later change shows |
| `test_settings_version.py` | Every change to a setting gives a new version, and a team cannot pass its cap |
| `test_snapshot.py` | A gateway is told exactly what it may use: no revoked key, no disabled team, nothing half finished |
| `test_announcing.py` | A change reaches Redis: the message, and a sealed copy in which a revoked key is missing |
| `test_catalog.py` | A new installation gets its models once, and what an admin changed stays |
| `test_operate.py` | An operator can create a team and a key and revoke it, and the audit log knows |
| `test_eval_hook.py` | The test hook creates what was asked for, and its limits hold, also when all come at once |
| `test_default_roles.py` | The default roles say what [the decision](../../../../../../docs/decisions/0015-roles-and-permissions-v1.md) says |
| `test_connection.py` | `/ready` says yes only when the service can log in and finds its tables |
| `test_commands.py` | The two real commands work, each in its own process, and never print a password |
| `test_migrations.py` | Migrations run forwards and backwards, and the users have no special powers |
| `throwaway_server.py`, `teams.py`, `conftest.py` | Helpers: the server, teams to test with, and what all tests share |

A test logs in as the real database user of a service, because an administrator is not bound by any of the rules.
