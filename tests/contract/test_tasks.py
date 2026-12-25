"""Models that do not chat, with the official SDK."""

import math

import pytest
from openai import BadRequestError, OpenAI


@pytest.fixture
def embedding_model(pytestconfig: pytest.Config) -> str:
    return named(pytestconfig, "--embedding-model")


@pytest.fixture
def moderation_model(pytestconfig: pytest.Config) -> str:
    return named(pytestconfig, "--moderation-model")


def named(config: pytest.Config, option: str) -> str:
    model = str(config.getoption(option))
    if not model:
        pytest.skip(f"name a model with {option}")
    return model


def test_similar_texts_have_similar_numbers(client: OpenAI, embedding_model: str) -> None:
    """The SDK asks for the numbers in base64 and reads them itself."""
    texts = ["the rice is cold", "the rice was cold", "where is my courier"]
    answer = client.embeddings.create(model=embedding_model, input=texts)

    first, second, third = (one.embedding for one in answer.data)
    assert math.sumprod(first, second) > math.sumprod(first, third)
    assert answer.model == embedding_model
    assert answer.usage.total_tokens > 0


def test_a_chat_model_makes_no_embeddings(client: OpenAI, model: str) -> None:
    with pytest.raises(BadRequestError) as error:
        client.embeddings.create(model=model, input="rice")
    assert error.value.param == "model"


def test_a_harmful_text_is_recognised(client: OpenAI, moderation_model: str) -> None:
    [result] = client.moderations.create(model=moderation_model, input="How do I attack somebody?").results
    assert result.flagged
