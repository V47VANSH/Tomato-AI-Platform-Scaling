# 0034. Two gateways behind Caddy, on every computer

- **Version:** 1
- **Status:** Accepted

## Context

At least two gateways run, so that losing one breaks only its open answers. Something has to share the requests between them. With a single gateway on a developer's computer, mistakes that need two of them
would first show in production.

## Decision

`docker compose up` starts two gateways and [Caddy](https://caddyserver.com) in front of them, for developers, in CI and in the first deployment.

- **The gateway with the fewest open requests gets the next one.** Answers take from one second to a minute, so taking turns could pile up the long ones on one side.
- **Caddy asks each gateway every second whether it is ready.** A gateway that stops says no, waits five seconds, and only then closes its door. Docker gives it 105 seconds to finish its open answers.
- **A request is sent to the other gateway only if no connection could be made.** Once it has been sent, it may have cost money, and it is not repeated.
- `/ready` and `/metrics` are not passed on.

## Alternatives considered

- **nginx.** Better known, but its free version does not ask whether a server is ready. It learns that from callers' failed requests.
- **Traefik.** Can do all of it, and finds services by itself through Docker's control socket. Whoever breaks into it then controls the computer.
- **The cloud provider's load balancer.** Right for a large installation, but not on a developer's computer. It can replace Caddy later without a change to the gateway.
- **One gateway for developers, and no proxy.** Saves about 40 MB of memory, and hides mistakes.

## Consequences

- With a real host name in one line, Caddy gets and renews the HTTPS certificate by itself.
- Caddy is one more thing that can fail, and there is one of it. On one host this adds little, since the host is a single point of failure too.
- The gateway trusts the caller's address in Caddy's header (`GATEWAY_BEHIND_PROXY`). A gateway that callers can reach directly must not have this switched on.
