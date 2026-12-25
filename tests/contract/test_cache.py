"""The cache: the same question gets the same answer at once, and a question that only looks alike never does."""

import time
import uuid

import pytest
from openai import OpenAI

# Each test asks about a product of its own, so that no test finds the answers of an earlier run.


@pytest.fixture
def product() -> str:
    return "the blue " + uuid.uuid4().hex.translate(str.maketrans("0123456789", "ghijklmnop"))  # a word without digits


def ask(client: OpenAI, model: str, question: str, **settings: object) -> tuple[str, str]:
    """What the header says about the cache, and the answer."""
    messages = [{"role": "user", "content": question}]
    answer = client.chat.completions.with_raw_response.create(model=model, messages=messages, **settings)  # type: ignore[call-overload]
    time.sleep(0.3)  # an answer is kept after its last byte
    return answer.headers["x-tomato-cache"], answer.parse().choices[0].message.content


def test_the_same_question_is_answered_at_once(client: OpenAI, model: str, product: str) -> None:
    first = ask(client, model, f"How do I clean {product}?")
    again = ask(client, model, f"Hi, how do I clean {product} please?")
    assert (first[0], again[0], again[1]) == ("miss", "hit", first[1])


def test_other_words_with_the_same_meaning(client: OpenAI, model: str) -> None:
    ask(client, model, "How can I contact support?")
    assert ask(client, model, "How do I get in touch with customer support?")[0] == "hit"


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Refund order 1042 for {}", "Refund order 1043 for {}"),
        ("How do I switch on {}?", "How do I switch off {}?"),
        ("Is {} vegetarian?", "Is {} not vegetarian?"),
    ],
)
def test_near_misses_get_an_answer_of_their_own(
    client: OpenAI, model: str, product: str, first: str, second: str
) -> None:
    assert ask(client, model, first.format(product))[0] == "miss"
    assert ask(client, model, second.format(product))[0] == "miss"


def test_what_does_not_use_the_cache(client: OpenAI, model: str, product: str) -> None:
    question = f"What does {product} cost?"
    ask(client, model, question)
    assert ask(client, model, question, temperature=0.9)[0] == "bypass"
    assert ask(client, model, question, extra_headers={"X-Tomato-Cache": "bypass"})[0] == "bypass"
    assert ask(client, model, "Where is my order?")[0] == "bypass"
    assert ask(client, model, question)[0] == "hit"
