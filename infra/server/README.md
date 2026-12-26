# One server

What is different on a server, and how new versions get there ([why so](../../docs/decisions/0072-deployment-by-pipeline-v1.md)).

| File | Job |
|---|---|
| [compose.yaml](compose.yaml) | Put on top of the main one: services start again, logs have a limit, and the proxy believes the web server in front of it |
| [scripts/deploy.py](../../scripts/deploy.py) | Runs on the server. Builds a commit, starts it, and goes back if it does not start |
| [scripts/check_live.py](../../scripts/check_live.py) | Asks a running installation from outside |
| [.github/workflows/deploy.yml](../../.github/workflows/deploy.yml) | Does both after every push to `main` for which all checks passed |

## How a change gets there

```
push to main  ->  all checks of ci.yml  ->  the server builds the commit  ->  gateway 1, then gateway 2, then the rest  ->  asked from outside
                                                                          ->  does not start: the earlier commit again
```

**Go back by hand:** `gh workflow run deploy.yml --field commit=<all 40 letters and digits of an earlier commit>`. Tables are only ever added to in a way that the version before still works with, so they stay.

## Set up a server

1. Docker with Compose, Git, Python 3, and a web server with HTTPS in front of ports 8090 and 3000, such as Caddy. No other port of the platform is open to the internet.
2. Clone the repository. In its `.env`, replace every password and token of [.env.example](../../.env.example), and add `COMPOSE_FILE=compose.yaml:infra/server/compose.yaml`.
3. `docker compose up -d --wait --build`

## Let the pipeline deploy

1. The server needs to read the repository: for a private one, a deploy key without the right to write.
2. Make a key pair only for the pipeline, `ssh-keygen -t ed25519 -N "" -f deploy-key`. In `~/.ssh/authorized_keys` on the server, the public half gets one program and nothing else:

   ```
   command="python3 <the clone>/scripts/deploy.py",restrict ssh-ed25519 AAAA...
   ```
3. In the settings of the repository on GitHub, under "Secrets and variables", "Actions":

| Name | Kind | What |
|---|---|---|
| `DEPLOY_KEY` | Secret | The private half of the key |
| `DEPLOY_TO` | Variable | `user@address`. Without it, nothing is deployed |
| `DEPLOY_HOST_KEY` | Variable | The line of the server from `ssh-keyscan -t ed25519 <address>`, compared with the server itself |
| `LIVE_GATEWAY`, `LIVE_CONSOLE` | Variable | The public addresses, for the check from outside |
