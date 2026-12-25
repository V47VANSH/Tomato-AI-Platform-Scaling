import { expect, test } from "vitest";

import { readMessages } from "@/words/messages";

test("a question and its answer", () => {
  const request = {
    messages: [
      { role: "system", content: "Be short." },
      {
        role: "user",
        content: [
          { type: "text", text: "What is this?" },
          { type: "image_url", image_url: {} },
        ],
      },
    ],
  };
  const response = { content: "A tomato.", tool_calls: "buy {}" };
  expect(readMessages({ request, response })).toEqual([
    { who: "Instructions", words: "Be short." },
    { who: "Question", words: "What is this?\n(image_url)" },
    { who: "Answer", words: "A tomato.\n\nwants to use buy {}" },
  ]);
});

test("a model that wants to use a tool, and what the tool said", () => {
  const call = { id: "1", type: "function", function: { name: "find_order", arguments: '{"id": 7}' } };
  const request = {
    messages: [
      { role: "assistant", content: null, tool_calls: [call] },
      { role: "tool", content: "{}" },
    ],
  };
  expect(readMessages({ request })).toEqual([
    { who: "Answer", words: 'wants to use find_order with {"id": 7}' },
    { who: "Result of a tool", words: "{}" },
  ]);
});

test.each([
  {},
  { request: null, response: null },
  { request: "text", response: 5 },
  { request: { messages: "text" }, response: { content: null, tool_calls: null } },
  { request: { messages: [null, 1, "text"] } },
])("nothing that a caller sent can break the page: %j", (kept) => {
  expect(readMessages(kept)).toEqual([]);
});

test("a message without a text says so", () => {
  expect(readMessages({ request: { messages: [{ role: "user" }] } })).toEqual([
    { who: "Question", words: "(no text)" },
  ]);
});
