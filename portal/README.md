# portal (Next.js)

Two separate things in one project: the internal **console** for employees, and later the public support chat for customers
([ADR 0027](../docs/decisions/0027-customers-and-employees-v1.md)). Only the console is built.

The console is modelled on the TrueFoundry AI Gateway console and adapted for Tomato. Its pages: [architecture](../docs/architecture-v4.md#console-pages).

**Try it:** `docker compose --env-file .env --env-file tests/pretend-login.env up -d --wait` in the main folder, then open <http://localhost:3000>. The email and the password of
the first admin are in [tests/pretend-login.env](../tests/pretend-login.env). With an account at Supabase, leave the second file out.

## How it works

```
browser  ->  server side of the console  ->  control plane  ->  database
                                         ->  gateway  ->  a model           (the playground)
```

The browser gets finished pages and never asks another service. The server side passes on who is signed in, and the control plane decides what they may see and change
([ADR 0013](../docs/decisions/0013-console-hosting-v1.md)).

- **The session is in a cookie that no script can read.** It is renewed a minute before it ends.
- **A changed field breaks the build and not the user.** The client is made from [the description of the API](../contracts/control-plane.openapi.json), and TypeScript checks every page against it.
- **A button that would be refused is not shown.** That is only politeness: the control plane checks each change again.

**Must not:** load console code in the chat, hold a control-plane credential where a script in the browser can read it, or be the only place a permission is checked.

## Files

Read [proxy.ts](src/proxy.ts) first, then `src/app/teams/[team]/layout.tsx` and one page beside it.

| Where | What |
|---|---|
| [src/proxy.ts](src/proxy.ts) | Every request comes through here first: is there a session, is it ending, what may the page load? |
| [src/session/](src/session) | `login-service.ts` the three calls to Supabase, `cookie.ts` how a session is kept, `renewal.ts` when it is renewed, `doors.ts` who gets in without one, `safety-headers.ts` what a browser may do with our pages, `our-page.ts` whether one of our own pages asks, `current.ts` the session for a page |
| [src/control-plane/](src/control-plane) | `client.ts` the typed client, `answers.ts` what a refusal means for a page or a form, `frame.ts` who is signed in and what they may do, `schema.d.ts` made by a program |
| [src/gateway/](src/gateway) | `ask.ts` asks a model in the name of whoever is signed in, with a pass that never reaches the browser. `events.ts` reads an answer word by word, `find-trace.ts` finds what was written down about it |
| [src/app/api/playground/](src/app/api/playground) | The one address that a script of our pages calls. Everything else is a page or a form |
| [src/app/](src/app) | The pages. The folder is the address. `actions.ts` beside a page holds its changes; they run on the server side |
| [src/components/](src/components) | What several pages use. `frame/` is the menu around every page |
| [src/components/charts/](src/components/charts) | `time-chart.tsx` the one kind of chart we need, `scale.ts` its sums |
| [src/words/](src/words) | How numbers, times and results are written, what each number means, what was typed into a form, and the part of an address after the "?" |
| [src/settings.ts](src/settings.ts) | Where the other services are |
| [e2e/](e2e) | Tests in a real browser: `platform.ts` makes the people and teams of a test, `traffic.ts` their requests, `test.ts` signs them in, `kept.ts` searches all logs and disks for what they typed, `prepare.ts` runs before the first and after the last |

## Commands

In this folder, after `npm ci`:

| Command | Does |
|---|---|
| `npm run dev` | The console with your changes at once, on port 3000. Stop the one in Docker first: `docker compose stop portal` |
| `npm run check` | Format, likely mistakes, types, and whether the client fits the API |
| `npm test` | Unit tests. They need nothing else |
| `npm run test:browser` | Tests in a real browser. They need the platform with the pretend login, and once `npx playwright install chromium` |
| `npm run generate` | Makes the client again after a change of the API. First write its description: `uv run python -m control_plane.describe_api` in `platform/` |

`npm run dev` needs five settings, and `NEXT_TELEMETRY_DISABLED=1` keeps Next.js from reporting to its makers: `CONTROL_PLANE_URL=http://localhost:8000`, `GATEWAY_URL=http://localhost:8090`, `GATEWAY_PUBLIC_URL=http://localhost:8090`, `SUPABASE_URL=http://localhost:8901` and `SUPABASE_PUBLISHABLE_KEY=pretend-publishable`.

Start no container while the browser tests run, so also no tests with a database. A new container changes the network of the computer, and Chrome then drops whatever it is loading (`ERR_NETWORK_CHANGED`). A page comes without its styles, and a test fails that has found nothing.

## Known limits

- **A stolen copy of somebody's session works until its token ends, an hour at most, also after they sign out.** The control plane checks tokens without asking the login service
  ([ADR 0014](../docs/decisions/0014-supabase-login-v3.md)). Disabling the account stops it at the next click.
- The login service counts wrong passwords for each address on the internet, and all of the console's come from the console. So many wrong ones from one stranger could make signing in slow for everybody.
