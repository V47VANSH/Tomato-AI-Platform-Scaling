# What stays of personal data

The brief begins with phone numbers of customers in logs. These tests send invented personal data through the whole running platform, and then search everything that it has kept.

| File | Job |
|---|---|
| `test_nothing_personal_is_kept.py` | Sends six requests, one in Hindi and two that are refused, and searches |
| `requirements.txt` | The exact version of pytest |

| Where we search | What must be true |
|---|---|
| What the provider received | `[PHONE_1]` in place of the number, and the same for email, Aadhaar and PAN |
| Our error messages | They do not repeat what the caller has sent |
| Every file on every disk: Postgres, Redis and both gateways | The questions are there, their personal data is not |
| The logs of all services | Every request is there with its id, and no question |

The API key of the team is searched for as well, in all of these places. What people type into the console, such as a password, has a test of its own there: [portal/e2e/secrets.spec.ts](../../portal/e2e/secrets.spec.ts).

- **A search that finds nothing proves nothing.** So each test first has to find what must be there: a word that only its own questions contain, or their ids.
- **We read the files and do not ask the databases.** Postgres and Redis also write a journal of every change, and a value could be there although no table shows it.
- **The disks come from `compose.yaml`**, so the disk of a new service is searched too, without a change here.

## Run them

They need the local platform with test hooks and the mock provider, and take less than a minute. In the main folder:

```
docker compose --env-file .env --env-file tests/test-hooks.env up -d --wait
uv run --no-project --python 3.13 --with-requirements tests/privacy/requirements.txt pytest tests/privacy
```
