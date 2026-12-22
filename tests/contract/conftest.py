"""Which service the contract tests talk to. pytest reads this file by itself, before the tests."""

import os

import pytest
from openai import OpenAI


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add our own options to the pytest command. The defaults fit the mock provider."""
    parser.addoption("--address", default="http://127.0.0.1:8900", help="the service to test, without /v1")
    parser.addoption("--model", default="mock-ok", help="the model for plain and streamed answers")
    parser.addoption("--tool-model", default="mock-tool-call", help="the model for tool calls")


@pytest.fixture(scope="session")
def client(pytestconfig: pytest.Config) -> OpenAI:
    """The official SDK with nothing changed but the address, which is all a product team has to change."""
    return OpenAI(
        base_url=pytestconfig.getoption("--address") + "/v1",
        # From the environment, because a command stays visible in the terminal's history. The mock provider needs no key.
        api_key=os.environ.get("CONTRACT_API_KEY", "no-key-needed"),
        timeout=60,
        # A hidden second attempt could turn a failure into a pass.
        max_retries=0,
    )


@pytest.fixture(scope="session")
def model(pytestconfig: pytest.Config) -> str:
    return str(pytestconfig.getoption("--model"))


@pytest.fixture(scope="session")
def tool_model(pytestconfig: pytest.Config) -> str:
    return str(pytestconfig.getoption("--tool-model"))
