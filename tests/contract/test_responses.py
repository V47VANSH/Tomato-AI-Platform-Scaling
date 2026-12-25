"""OpenAI's newer format, with the official SDK. Strict: an answer that does not fit the SDK's types is an error."""

import json

import pytest
from openai import BadRequestError, OpenAI
from openai.types.responses import FunctionToolParam

FIND_ORDER: FunctionToolParam = {
    "type": "function",
    "name": "get_order",
    "description": "Find an order.",
    "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]},
    "strict": False,
}


@pytest.fixture(scope="module")
def strict(address: str, key: str) -> OpenAI:
    return OpenAI(base_url=address + "/v1", api_key=key, timeout=100, max_retries=0, _strict_response_validation=True)


def test_a_whole_answer(strict: OpenAI, model: str) -> None:
    answer = strict.responses.create(model=model, instructions="Be kind.", input="Say hello.")

    assert answer.status == "completed"
    assert answer.output_text
    assert answer.instructions == "Be kind."
    assert answer.usage is not None
    assert answer.usage.total_tokens == answer.usage.input_tokens + answer.usage.output_tokens > 0


def test_a_streamed_answer(strict: OpenAI, model: str) -> None:
    """The SDK puts the pieces together itself, and compares them with what it knows of the format."""
    with strict.responses.stream(model=model, input="Say hello.") as events:
        text = "".join(event.delta for event in events if event.type == "response.output_text.delta")
        answer = events.get_final_response()

    assert text
    assert (answer.status, answer.output_text) == ("completed", text)


@pytest.mark.parametrize("stream", [False, True])
def test_a_tool_is_called_and_its_result_answered(strict: OpenAI, tool_model: str, stream: bool) -> None:
    question = "Where is order 7? Use the tool."
    if stream:
        with strict.responses.stream(model=tool_model, input=question, tools=[FIND_ORDER]) as events:
            asked = events.get_final_response()
    else:
        asked = strict.responses.create(model=tool_model, input=question, tools=[FIND_ORDER])  # type: ignore[assignment]

    [call] = [item for item in asked.output if item.type == "function_call"]
    assert call.name == "get_order"
    assert isinstance(json.loads(call.arguments), dict)

    result = {"type": "function_call_output", "call_id": call.call_id, "output": '{"status": "on its way"}'}
    history = [{"role": "user", "content": question}, *(item.model_dump() for item in asked.output), result]
    answer = strict.responses.create(model=tool_model, input=history, tools=[FIND_ORDER])  # type: ignore[arg-type]
    assert answer.output_text


def test_what_needs_a_stored_answer_is_refused(strict: OpenAI, model: str) -> None:
    with pytest.raises(BadRequestError) as error:
        strict.responses.create(model=model, input="And then?", previous_response_id="resp_1")

    assert error.value.param == "previous_response_id"
