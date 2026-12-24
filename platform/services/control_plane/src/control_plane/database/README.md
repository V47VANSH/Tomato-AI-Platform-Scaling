# database

The tables of the main database, the rules that keep teams apart, and the database users. The design, with a picture of the tables:
[database](../../../../../../docs/database-v1.md).

```
uv run --env-file ../.env python -m control_plane.database
```

Run it in `platform/`. It does only what is missing, so it is safe to run again.

## Files, in reading order

| File | Job |
|---|---|
| `__main__.py` | The command above: first the users, then the tables, then the first providers, models and routes from [`catalog/`](../catalog) |
| `users.py` | Creates one database user for each service, with no special powers. Needs the administrator |
| `connection.py` | The connections of the running service, and whether the database is ready |
| `migrate.py` | Moves the tables forwards, or back to nothing, as the user `migrator` |
| `sql_files.py` | Runs the SQL files of a migration |
| `migrations/versions/sql_0001/` | Teams, roles, keys, models, routes. **`4_row_rules.sql` is what keeps teams apart** |
| `migrations/versions/sql_0002/` | The audit log and the function that adds to it |
| `migrations/versions/sql_0003/` | A team's budget and guardrail policy, and the one version that changes with every setting |
| `migrations/versions/sql_0004/` | An index that counts the uses of the test hook |
| `migrations/versions/sql_0005/` | Only texts may be blocked topics |
| `migrations/env.py` | Alembic, the tool that remembers which migrations have run, starts here |

## Add a migration

1. Add `migrations/versions/0005_<name>.py`, a copy of `0002_audit_log.py` with new numbers, and the folder `sql_0005/`.
2. Write `1_<name>.sql`, and `undo.sql` that takes all of it back.
3. A new table needs `ENABLE ROW LEVEL SECURITY`, its rules, and rights for the users that need it. The tests fail without the first.
4. A new table in `control` also needs the trigger `settings_change`, or gateways will not notice its changes. The tests check this too.
5. Never change a migration that has run anywhere else. Add the next one.

## Three things to know

- **A row that no rule allows does not exist for that user.** A forgotten filter returns nothing, not another team's data.
- A `CHECK` accepts "unknown", which is what comparing with an empty value gives. Say what should happen with an empty value.
- A foreign key ignores a row in which one of its columns is empty. That is why shared rows have rules of their own.
