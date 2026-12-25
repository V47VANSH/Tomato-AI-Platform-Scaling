import { expect, test } from "vitest";

import { describePlaces, NEW_CHECK, readCheck, writeCheck } from "@/words/checks";

test("a check is the same after it was read and written", () => {
  const typed = {
    ...NEW_CHECK,
    kind: "words" as const,
    when_found: "hide" as const,
    values: "Basil\nSaffron",
    patterns: "a,b",
  };
  const read = readCheck(typed);
  if ("problem" in read) throw new Error(read.problem);
  expect(read.values).toEqual(["Basil", "Saffron"]);
  expect(writeCheck(read)).toEqual(typed);
});

test("fields of another kind of check are left out", () => {
  const read = readCheck({ ...NEW_CHECK, kind: "sql", when_found: "hide", values: "left over", patterns: "x" });
  expect(read).toMatchObject({ when_found: "refuse", values: [], patterns: [] });
  expect(readCheck({ ...NEW_CHECK, kind: "length", longest: "many" })).toHaveProperty("problem");
});

test("places in words", () => {
  expect(describePlaces(["question", "before_tool"])).toBe("the question, before a tool");
});
