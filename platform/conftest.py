"""Rules for all Python tests: which kind a test is, and what a unit test may not do.

The folder decides the kind, so nobody can forget to say it:  tests/unit/  or  tests/integration/
Run one kind with  pytest -m unit  or  pytest -m integration.
"""

import logging
import socket
import sys
from collections.abc import Iterator
from typing import NoReturn

import pytest

KINDS = ["unit", "integration"]


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark every test with its kind. pytest calls this after it has found all tests."""
    for item in items:
        kinds = [kind for kind in KINDS if kind in item.path.parts]
        if len(kinds) != 1:
            raise pytest.UsageError(f"{item.path} must be in a folder named unit or integration")
        item.add_marker(kinds[0])


@pytest.fixture(autouse=True)
def logs_as_before() -> Iterator[None]:
    """Setting up logs changes the whole process. Put everything back, so that no test depends on the one before it."""
    root = logging.getLogger()
    handlers, level, crash_hook = root.handlers, root.level, sys.excepthook
    yield
    logging.captureWarnings(False)
    logging.raiseExceptions = True
    root.handlers, sys.excepthook = handlers, crash_hook
    root.setLevel(level)


@pytest.fixture(autouse=True)
def no_network_in_unit_tests(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """A unit test that needs a network or a database is an integration test in the wrong folder."""
    if request.node.get_closest_marker("unit") is None:
        return

    def refuse(*_: object) -> NoReturn:
        raise AssertionError("a unit test tried to open a connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
