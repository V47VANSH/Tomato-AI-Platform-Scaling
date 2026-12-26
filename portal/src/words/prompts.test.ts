import { expect, test } from "vitest";

import type { PromptVersion } from "@/control-plane/schema";
import { compare } from "@/words/compare";
import { findVariables, newlyNeeded, writePromptCode, writeWhole } from "@/words/prompts";

test("variables are found once, and only names", () => {
  expect(findVariables(["Hi {{name}}, {{ order_id }}", "{{name}} {{1st}} {{}} {name}"])).toEqual(["name", "order_id"]);
});

test("only a variable that programs do not know yet, and that has no usual value, breaks them", () => {
  const live = { variables: [{ name: "name", usual: "friend" }] };
  const next = {
    variables: [
      { name: "name", usual: null },
      { name: "city", usual: null },
      { name: "tone", usual: "kind" },
    ],
  };
  expect(newlyNeeded(next, live)).toEqual(["city"]);
  expect(newlyNeeded(next, undefined)).toEqual([]);
});

test("two texts are compared line by line", () => {
  const signs = { same: " ", gone: "-", new: "+" };
  const shown = (before: string, after: string) =>
    compare(before, after)
      .map(({ kind, text }) => signs[kind] + text)
      .join("\n");
  expect(shown("a\nb\nc", "a\nc\nd")).toBe(" a\n-b\n c\n+d");
  expect(shown("a\nold\nz", "a\nnew\nz")).toBe(" a\n-old\n+new\n z");
  expect(shown("a", "a")).toBe(" a");
});

test("a program names the prompt and its values, and no version", () => {
  const { Python } = writePromptCode("https://gateway.example", "support-reply", ["city"]);
  expect(Python).toContain('extra_body={"tomato": {"prompt":{"name":"support-reply","variables":{"city":"…"}}}}');
});

test("a version as text has everything that a release changes", () => {
  const version = {
    messages: [{ role: "system", content: "Be kind." }],
    model: null,
    temperature: null,
    max_tokens: null,
    answer_schema: null,
  } as unknown as PromptVersion;
  expect(writeWhole(version)).toBe("Instructions:\nBe kind.");
  expect(writeWhole({ ...version, model: "small", temperature: 0, max_tokens: 100, answer_schema: { a: 1 } })).toBe(
    'Instructions:\nBe kind.\n\nModel: small\n\nTemperature: 0\n\nLongest answer: 100 tokens\n\nForm of the answer:\n{\n  "a": 1\n}',
  );
});
