"""The official OpenAI SDK must get every kind of answer: plain, streamed and with a tool call.

The checks fit any model, so they never compare exact words.
"""

import json

from openai import OpenAI
from openai.types.chat import ChatCompletionToolParam, ChatCompletionUserMessageParam
from openai.types.completion_usage import CompletionUsage

QUESTION: ChatCompletionUserMessageParam = {
    "role": "user",
    "content": "What is the status of order 1042? Use the tool if you have one.",
}

LOOKUP_ORDER: ChatCompletionToolParam = {
    "type": "function",
    "function": {
        "name": "lookup_order",
        "description": "Reads one order",
        "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]},
    },
}


def check_usage(usage: CompletionUsage | None) -> None:
    assert usage is not None
    assert usage.prompt_tokens > 0
    assert usage.completion_tokens > 0
    # Not "equal": some providers count hidden reasoning only in the total.
    assert usage.total_tokens >= usage.prompt_tokens + usage.completion_tokens


def test_plain_answer(client: OpenAI, model: str) -> None:
    completion = client.chat.completions.create(model=model, messages=[QUESTION])

    assert completion.object == "chat.completion"
    assert completion.choices[0].message.role == "assistant"
    assert completion.choices[0].message.content
    assert completion.choices[0].finish_reason == "stop"
    check_usage(completion.usage)


def test_streamed_answer(client: OpenAI, model: str) -> None:
    stream = client.chat.completions.create(
        model=model, messages=[QUESTION], stream=True, stream_options={"include_usage": True}
    )

    text = ""
    finish_reasons = []
    usage = None
    for chunk in stream:
        assert chunk.object == "chat.completion.chunk"
        if chunk.usage is not None:
            usage = chunk.usage
        for choice in chunk.choices:
            text += choice.delta.content or ""
            if choice.finish_reason is not None:
                finish_reasons.append(choice.finish_reason)

    assert text
    assert finish_reasons == ["stop"]
    check_usage(usage)


def test_plain_tool_call(client: OpenAI, tool_model: str) -> None:
    completion = client.chat.completions.create(model=tool_model, messages=[QUESTION], tools=[LOOKUP_ORDER])

    choice = completion.choices[0]
    assert choice.finish_reason == "tool_calls"
    assert choice.message.tool_calls is not None
    call = choice.message.tool_calls[0]
    assert call.type == "function"
    assert call.id
    assert call.function.name == "lookup_order"
    assert isinstance(json.loads(call.function.arguments), dict)


def test_streamed_tool_call(client: OpenAI, tool_model: str) -> None:
    stream = client.chat.completions.create(model=tool_model, messages=[QUESTION], tools=[LOOKUP_ORDER], stream=True)

    # The id and the name arrive once. The arguments arrive in pieces that must be joined.
    call_ids = []
    names = []
    arguments = ""
    finish_reasons = []
    for chunk in stream:
        for choice in chunk.choices:
            if choice.finish_reason is not None:
                finish_reasons.append(choice.finish_reason)
            for piece in choice.delta.tool_calls or []:
                assert piece.index == 0, "one question about one order needs only one call"
                if piece.id:
                    call_ids.append(piece.id)
                if piece.function and piece.function.name:
                    names.append(piece.function.name)
                if piece.function and piece.function.arguments:
                    arguments += piece.function.arguments

    assert finish_reasons == ["tool_calls"]
    assert len(call_ids) == 1
    assert names == ["lookup_order"]
    assert isinstance(json.loads(arguments), dict)


def test_answer_after_a_tool_result(client: OpenAI, tool_model: str) -> None:
    """The second half of every agent's loop: send the tool's result back and get an answer in words."""
    first = client.chat.completions.create(model=tool_model, messages=[QUESTION], tools=[LOOKUP_ORDER])
    calls = first.choices[0].message.tool_calls
    assert calls is not None
    assert calls[0].type == "function"

    second = client.chat.completions.create(
        model=tool_model,
        tools=[LOOKUP_ORDER],
        messages=[
            QUESTION,
            {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": calls[0].id,
                        "type": "function",
                        "function": {"name": calls[0].function.name, "arguments": calls[0].function.arguments},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": calls[0].id, "content": '{"order_id": "1042", "status": "on its way"}'},
        ],
    )

    assert second.choices[0].finish_reason == "stop"
    assert second.choices[0].message.content
