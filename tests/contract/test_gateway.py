"""What the brief asks of the gateway beyond OpenAI's own format. These tests need a gateway and not only a provider."""

import json
import urllib.request

import pytest
from openai import APIStatusError, AuthenticationError, BadRequestError, OpenAI
from openai.types.chat import ChatCompletionUserMessageParam

QUESTION: ChatCompletionUserMessageParam = {"role": "user", "content": "Say hello."}


def read_providers(address: str) -> list[str]:
    with urllib.request.urlopen(address + "/api/eval/providers", timeout=15) as answer:  # noqa: S310
        content = json.load(answer)
    return [str(name) for name in content["providers"]]


@pytest.mark.parametrize("name", ["auto", "a-model-that-nobody-has"])
def test_an_unknown_model_is_chosen_by_our_policy(client: OpenAI, name: str) -> None:
    answer = client.chat.completions.with_raw_response.create(model=name, messages=[QUESTION])

    assert answer.parse().choices[0].message.content
    # Whoever pays or debugs must see who really answered.
    assert answer.headers["X-Tomato-Provider"]
    assert answer.headers["X-Tomato-Model"] == answer.parse().model
    assert answer.headers["X-Request-Id"]


@pytest.mark.parametrize("stream", [False, True])
def test_every_provider_may_fail(client: OpenAI, address: str, stream: bool) -> None:
    """The evaluators' test: whichever provider they let fail, another one answers."""
    providers = read_providers(address)
    assert len(providers) >= 2, "with a single provider there is nobody to take over"

    for name in providers:
        failing = {"X-Tomato-Chaos": f"fail-provider={name}"}
        if stream:
            with client.chat.completions.with_raw_response.create(
                model="auto", messages=[QUESTION], stream=True, extra_headers=failing
            ).parse() as chunks:
                text = "".join(choice.delta.content or "" for chunk in chunks for choice in chunk.choices)
        else:
            answer = client.chat.completions.with_raw_response.create(
                model="auto", messages=[QUESTION], extra_headers=failing
            )
            text = answer.parse().choices[0].message.content or ""
            assert answer.headers["X-Tomato-Provider"] != name

        assert text, name


def test_a_wrong_key_is_an_authentication_error(client: OpenAI) -> None:
    stranger = client.with_options(api_key="tmt_" + "0" * 43)

    with pytest.raises(AuthenticationError) as error:
        stranger.chat.completions.create(model="auto", messages=[QUESTION])

    assert error.value.code == "invalid_api_key"


def test_a_mistake_in_the_request_is_named(client: OpenAI) -> None:
    with pytest.raises(BadRequestError) as error:
        client.chat.completions.create(model="auto", messages=[])

    assert error.value.param == "messages"


def test_an_unknown_chaos_is_refused(client: OpenAI) -> None:
    """Silence would let a test pass that tested nothing."""
    with pytest.raises(APIStatusError) as error:
        client.chat.completions.create(model="auto", messages=[QUESTION], extra_headers={"X-Tomato-Chaos": "explode"})

    assert error.value.status_code == 400


def test_an_explanation_names_the_model_that_then_answers(client: OpenAI) -> None:
    same_conversation = {"X-Tomato-Session": "explained"}
    question = {"model": "auto", "messages": [QUESTION]}
    explained = client.post("/explain", body=question, cast_to=object, options={"headers": same_conversation})
    assert isinstance(explained, dict)
    assert explained["refusal"] is None
    assert explained["models"][0]["is_asked"]

    answer = client.chat.completions.create(model="auto", messages=[QUESTION], extra_headers=same_conversation)
    assert answer.model == explained["would_answer"]
