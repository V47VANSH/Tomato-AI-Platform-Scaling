import { expect, test } from "vitest";

import { type Turn, writeQuestion } from "@/app/teams/[team]/playground/messages";

const turn = (key: number, question: string, words: string, state: Turn["state"] = "whole"): Turn => ({
  key,
  question,
  words,
  state,
});

test("the first question, without anything else", () => {
  const question = writeQuestion({ model: "auto", system: "" }, [], "Hello");
  expect(JSON.parse(JSON.stringify(question))).toEqual({
    model: "auto",
    messages: [{ role: "user", content: "Hello" }],
  });
});

test("a later one brings the instructions and what was said, but no question that nobody answered", () => {
  const before = [
    turn(1, "Where is my order?", "On its way."),
    turn(2, "When?", "", "failed"),
    turn(3, "Are you there?", "Yes, I", "stopped"),
  ];
  const settings = { model: "support-chat", system: "Be short.", temperature: 0, max_tokens: 50 };
  expect(writeQuestion(settings, before, "And now?")).toEqual({
    model: "support-chat",
    messages: [
      { role: "system", content: "Be short." },
      { role: "user", content: "Where is my order?" },
      { role: "assistant", content: "On its way." },
      { role: "user", content: "Are you there?" },
      { role: "assistant", content: "Yes, I" },
      { role: "user", content: "And now?" },
    ],
    temperature: 0,
    max_tokens: 50,
  });
});
