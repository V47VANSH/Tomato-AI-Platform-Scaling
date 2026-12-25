"""Which service the contract tests talk to. pytest reads this file by itself, before the tests."""

import json
import os
import urllib.error
import urllib.request

import pytest
from openai import OpenAI


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add our own options to the pytest command. The defaults fit the gateways of compose.yaml."""
    parser.addoption("--address", default="http://127.0.0.1:8090", help="the service to test, without /v1")
    parser.addoption("--model", default="auto", help="the model for plain and streamed answers")
    parser.addoption("--mock", default="", help="the mock provider behind the gateways, if there is one")
    parser.addoption("--tool-model", default="auto", help="the model for tool calls")
    parser.addoption("--embedding-model", default="", help="a model for embeddings, if there is one")
    parser.addoption("--moderation-model", default="", help="a model for moderation, if there is one")


@pytest.fixture(scope="session")
def address(pytestconfig: pytest.Config) -> str:
    return str(pytestconfig.getoption("--address"))


@pytest.fixture(scope="session")
def key(address: str) -> str:
    """The key from CONTRACT_API_KEY, or one of a new team, as the evaluators make it."""
    given = os.environ.get("CONTRACT_API_KEY")
    if given:
        return given
    request = urllib.request.Request(address + "/api/eval/team", data=b"{}", method="POST")  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=15) as answer:  # noqa: S310
            return str(json.load(answer)["api_key"])
    except urllib.error.HTTPError as error:
        with error:
            if error.code != 404:
                raise
        pytest.fail("Set CONTRACT_API_KEY, or start the gateways with TOMATO_EVAL_HOOKS=1 so that we can make a key.")


@pytest.fixture(scope="session")
def client(address: str, key: str) -> OpenAI:
    """The official SDK with nothing changed but the address and the key: all that a product team has to change."""
    return OpenAI(
        base_url=address + "/v1",
        api_key=key,
        timeout=100,
        # A hidden second attempt could turn a failure into a pass.
        max_retries=0,
    )


@pytest.fixture(scope="session")
def model(pytestconfig: pytest.Config) -> str:
    return str(pytestconfig.getoption("--model"))


@pytest.fixture(scope="session")
def tool_model(pytestconfig: pytest.Config) -> str:
    return str(pytestconfig.getoption("--tool-model"))
