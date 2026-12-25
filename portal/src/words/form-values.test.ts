import { expect, test } from "vitest";

import { optional, readWhole, text } from "@/words/form-values";

test("a field is a text without spaces around it, also when it is missing or a file", () => {
  const form = new FormData();
  form.set("name", "  Refund agent ");
  form.set("file", new File(["x"], "x.txt"));
  expect([text(form, "name"), text(form, "missing"), text(form, "file")]).toEqual(["Refund agent", "", ""]);
});

test("an empty field and a wrong one are two things", () => {
  expect(optional("", readWhole)).toBeNull();
  expect(optional("12", readWhole)).toBe(12);
  expect(optional("0", readWhole)).toBe(0);
  expect(optional("twelve", readWhole)).toBe("wrong");
});

test.each([
  ["0", 0],
  ["1000000", 1_000_000],
  ["10,00,000", 1_000_000],
  ["1.5", null],
  ["-1", null],
  ["1e3", null],
  ["", null],
  ["99999999999999999999", null],
])("the whole number %j", (typed, number) => {
  expect(readWhole(typed)).toBe(number);
});
