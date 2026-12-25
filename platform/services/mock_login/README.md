# mock_login

A pretend [Supabase Auth](https://supabase.com/docs/guides/auth), as the [mock provider](../../../gateway/internal/mockprovider) is a pretend LLM. **For tests only, never in a deployment.**

- Our tests need no network and no account at Supabase ([why](../../../docs/decisions/0014-supabase-login-v3.md)).
- Whoever clones the repository can try the console at once: `docker compose --env-file .env --env-file tests/pretend-login.env up -d --wait`. The address and the password of the first admin are in that file.

It has only the addresses that the console and the control plane use, and answers them as Supabase does. [The same eight questions](../control_plane/tests/integration/test_both_login_services.py) are put to it in every test run, and by hand to a real project. Its accounts are in memory. After a restart only the first one is left, with the same id as before.

| File | Job |
|---|---|
| `app.py` | The addresses |
| `accounts.py` | Accounts, passwords and sessions |
| `tokens.py` | Signs a token as Supabase does, and shows the public key that checks it |
| `settings.py` | What can be chosen at the start. It reads the same variables as the control plane, so the two always fit |
| `__main__.py` | Starts it on port 8901 |
