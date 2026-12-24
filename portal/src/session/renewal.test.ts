import { expect, test } from "vitest";

import { isEnding } from "@/session/renewal";

const noon = Date.parse("2026-06-01T12:00:00Z");
const endingIn = (seconds: number) => ({ accessToken: "a", renewWith: "b", endsAt: noon / 1000 + seconds });

test.each([
  [3600, false],
  [60, false],
  [59, true],
  [0, true],
  [-86_400, true],
])("with %i seconds left, is it ending? %s", (seconds, expected) => {
  expect(isEnding(endingIn(seconds), noon)).toBe(expected);
});
