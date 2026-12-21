# 0001. One repository, several services

- **Version:** 1
- **Status:** Accepted

## Context

The brief expects separate gateway, control plane, trace pipeline, eval runner and agent. One person builds and explains all of it.

## Decision

One repository. Services are split where their failure or load must be separate: the gateway must survive every other part stopping. Python services share one workspace and one container image with different start commands.

## Alternatives considered

- **One application.** Fastest to build, but a slow report could slow live traffic, and it does not match the brief.
- **One repository per service.** Contract changes would need several coordinated commits, with no benefit for one person.

## Consequences

- One commit can change a contract and everything that uses it.
- Several processes run locally, so start-up must be one command.
