# 0072. A push to main reaches the server by itself, if every check has passed

- **Version:** 1
- **Status:** Accepted

## Context

There is one server. So far somebody copied the code there and started it by hand. That is easy to forget, and easy to do with a commit whose tests failed. And if the new version does not start, somebody has to know quickly how to go back.

## Decision

**The pipeline deploys, and only after every check.** `ci.yml` runs all tests, starts the whole platform once, searches the history for secrets and the images for known security holes. Only then it calls `deploy.yml`.

**The server builds the images itself,** from the same Compose file as everybody else. The old containers answer until the new images are ready.

**One gateway changes after the other.** The one that changes finishes its open answers first. The proxy sends new requests to the other one.

**A version that does not start is taken back.** "Started" means that every service says it is ready, within the time that Compose gives it. After that the pipeline asks the public addresses from outside, up to one real answer of a model.

**The key of the pipeline can do one thing.** The server accepts it only for `scripts/deploy.py`, whatever else is asked. That program takes a commit and refuses every one that is not in `main`. So with a stolen key somebody can bring back an older version, and cannot run anything of their own or read a password.

**One of our images with a serious known hole stops the pipeline,** if an update exists that closes it. Holes without an update do not count, and those in the images of Postgres, Redis and Caddy are only reported: nobody here could repair them, and people get used to a red pipeline.

## Alternatives considered

- **Build in the pipeline and store the images in a registry.** The usual way with several servers, and the server would need less power. Here it adds a registry, its password on the server, and gigabytes to move for one machine that builds in about two minutes.
- **A program on the server that looks for new commits,** such as Watchtower. No key would leave the server. But it does not know whether the tests have passed, and nobody sees in GitHub what happened.
- **Full SSH access for the pipeline.** Shorter to set up. Whoever gets into the pipeline would then own the server and all its passwords.

## Consequences

- A push needs about half an hour to arrive, because the chaos tests take a quarter of an hour.
- Building uses the processor of the server that is answering callers. With 8 cores nobody notices. With several servers, images belong into a registry.
- Taking back means the code, not the tables. A migration has to be written so that the version before it still works.
- Changing the file of the proxy interrupts it for about a second.
