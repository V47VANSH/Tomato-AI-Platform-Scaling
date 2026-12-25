import { expect, test } from "vitest";

import { readHeaders } from "@/words/providers";

test("headers are written one on each line", () => {
  expect(readHeaders("X-Team: food\n\n X-Url : https://a.example/b ")).toEqual({
    "X-Team": "food",
    "X-Url": "https://a.example/b",
  });
  expect(readHeaders("")).toEqual({});
});

test("a line that is no header is not dropped in silence", () => {
  for (const wrong of ["food", "X-Team:", ": food", "X Team: food", "X-Team: food\nand more"]) {
    expect(readHeaders(wrong), wrong).toBeNull();
  }
});
