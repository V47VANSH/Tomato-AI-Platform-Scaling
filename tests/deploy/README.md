# Tests of a deployment

They run [scripts/deploy.py](../../scripts/deploy.py) in a small repository of its own, with a pretend `docker` that writes down what it is asked. So nothing is built and no server is needed.

```
uvx pytest==9.2.0 tests/deploy
```

They show that one gateway changes after the other, that a version that does not start is taken back, that only commits of `main` can be deployed, and that changes made by hand on the server are not lost.

**Not shown:** whether real containers start. The CI job "One command starts everything" does that, and after each deployment [scripts/check_live.py](../../scripts/check_live.py) asks the live server from outside.
