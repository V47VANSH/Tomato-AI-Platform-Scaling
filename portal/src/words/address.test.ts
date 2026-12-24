import { expect, test } from "vitest";

import { oneOf, readText, withSearch } from "@/words/address";

const spans = ["day", "week"] as const;

test("only what we know is taken from an address", () => {
  expect(oneOf("week", spans)).toBe("week");
  for (const text of [undefined, "", "year", ["week"]]) expect(oneOf(text, spans)).toBe("day");
});

test("a text can be missing, empty or there twice", () => {
  expect([undefined, "", "  ", " gemini ", ["a", "b"]].map(readText)).toEqual([
    undefined,
    undefined,
    undefined,
    "gemini",
    "a",
  ]);
});

test("one value changes and the others stay", () => {
  const search = { span: "week", only: "errors", model: "a b&c" };
  expect(withSearch("/traces", search, { only: "refused" })).toBe("/traces?span=week&only=refused&model=a+b%26c");
  expect(withSearch("/traces", search, { only: undefined, model: undefined })).toBe("/traces?span=week");
  expect(withSearch("/traces", {}, {})).toBe("/traces");
});
